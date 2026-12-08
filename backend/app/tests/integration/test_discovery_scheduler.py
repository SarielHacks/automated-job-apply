"""Milestone 2A discovery config + APScheduler foundation tests."""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.discovery import ProfileSearchConfig
from app.services import discovery_service
from app.services.scheduler_service import job_id_for_profile, scheduler_service


async def _profile(client: httpx.AsyncClient, name: str, profile_name: str) -> dict:
    response = await client.post(
        "/api/v1/profiles",
        json={
            "name": name,
            "profile_name": profile_name,
            "target_roles": [profile_name],
            "core_skills": ["Python"],
            "location_preferences": ["Remote"],
        },
    )
    assert response.status_code == 201
    return response.json()


def test_profile_search_config_crud_and_uniqueness(db: Session) -> None:
    from app.models.profile import CandidateProfile

    profile = CandidateProfile(
        name="Godson Vincent",
        profile_name="DevOps/Cloud",
        target_roles=["DevOps"],
        core_skills=["AWS"],
        location_preferences=["Remote"],
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)

    first = discovery_service.get_or_create_search_config(db, profile.id)
    second = discovery_service.get_or_create_search_config(db, profile.id)
    assert first.id == second.id
    assert first.interval_minutes == 60
    assert first.min_match_score == 50.0

    from app.schemas.discovery import ProfileSearchConfigUpdate

    updated = discovery_service.update_search_config(
        db,
        profile.id,
        ProfileSearchConfigUpdate(
            keywords=["kubernetes", "aws"],
            locations=["Bengaluru", "Remote"],
            work_modes=["remote", "hybrid"],
            interval_minutes=30,
            min_match_score=65.0,
        ),
    )
    assert updated.keywords == ["kubernetes", "aws"]
    assert updated.interval_minutes == 30
    assert updated.work_modes == ["remote", "hybrid"]

    with pytest.raises(IntegrityError):
        db.add(
            ProfileSearchConfig(
                profile_id=profile.id,
                keywords=[],
                locations=[],
                work_modes=["remote"],
                min_match_score=50.0,
                interval_minutes=60,
            )
        )
        db.commit()
    db.rollback()
    assert (db.scalar(select(func.count()).select_from(ProfileSearchConfig)) or 0) == 1


async def test_discovery_source_crud(client: httpx.AsyncClient) -> None:
    created = await client.post(
        "/api/v1/discovery/sources",
        json={
            "source_type": "ashby_board",
            "name": "Ashby - Linear",
            "identifier": "linear",
            "config_json": {"board": "linear"},
            "is_active": True,
        },
    )
    assert created.status_code == 201
    source_id = created.json()["id"]
    assert created.json()["source_type"] == "ashby_board"

    listed = await client.get("/api/v1/discovery/sources")
    assert listed.status_code == 200
    assert any(item["id"] == source_id for item in listed.json())

    patched = await client.patch(
        f"/api/v1/discovery/sources/{source_id}",
        json={"is_active": False, "name": "Ashby - Linear (paused)"},
    )
    assert patched.status_code == 200
    assert patched.json()["is_active"] is False
    assert patched.json()["name"] == "Ashby - Linear (paused)"

    deleted = await client.delete(f"/api/v1/discovery/sources/{source_id}")
    assert deleted.status_code == 204
    listed_after = await client.get("/api/v1/discovery/sources")
    assert all(item["id"] != source_id for item in listed_after.json())


async def test_scheduler_start_pause_resume_stop_updates_next_run(client: httpx.AsyncClient) -> None:
    profile = await _profile(client, "Godson Vincent", "DevOps/Cloud")
    profile_id = profile["id"]

    await client.put(
        f"/api/v1/profiles/{profile_id}/search-config",
        json={"interval_minutes": 30, "keywords": ["devops"]},
    )

    started = await client.post(f"/api/v1/profiles/{profile_id}/scheduler/start")
    assert started.status_code == 200
    body = started.json()
    assert body["is_enabled"] is True
    assert body["is_paused"] is False
    assert body["next_run_at"] is not None
    assert scheduler_service.scheduler.get_job(job_id_for_profile(profile_id)) is not None

    paused = await client.post(f"/api/v1/profiles/{profile_id}/scheduler/pause")
    assert paused.status_code == 200
    assert paused.json()["is_paused"] is True
    assert paused.json()["is_enabled"] is True
    assert paused.json()["next_run_at"] is None

    resumed = await client.post(f"/api/v1/profiles/{profile_id}/scheduler/resume")
    assert resumed.status_code == 200
    assert resumed.json()["is_paused"] is False
    assert resumed.json()["next_run_at"] is not None

    stopped = await client.post(f"/api/v1/profiles/{profile_id}/scheduler/stop")
    assert stopped.status_code == 200
    assert stopped.json()["is_enabled"] is False
    assert stopped.json()["next_run_at"] is None
    assert scheduler_service.scheduler.get_job(job_id_for_profile(profile_id)) is None


async def test_manual_discovery_run_creates_run_log(client: httpx.AsyncClient) -> None:
    profile = await _profile(client, "Godson Vincent", "DevOps/Cloud")
    profile_id = profile["id"]

    run = await client.post(f"/api/v1/profiles/{profile_id}/discovery/run-now")
    assert run.status_code == 200
    payload = run.json()
    assert payload["trigger_type"] == "manual"
    assert payload["status"] == "completed"
    assert payload["jobs_fetched"] == 0
    assert payload["finished_at"] is not None

    logs = await client.get(f"/api/v1/profiles/{profile_id}/discovery/logs")
    assert logs.status_code == 200
    assert len(logs.json()) >= 1
    assert logs.json()[0]["id"] == payload["id"]

    config = await client.get(f"/api/v1/profiles/{profile_id}/search-config")
    assert config.status_code == 200
    assert config.json()["last_run_at"] is not None


async def test_discovery_configs_isolated_across_profiles(client: httpx.AsyncClient) -> None:
    profile_a = await _profile(client, "Godson Vincent", "DevOps/Cloud")
    profile_b = await _profile(client, "Jeslin Elsa Shaiju", "Cybersecurity/VAPT")

    await client.put(
        f"/api/v1/profiles/{profile_a['id']}/search-config",
        json={"keywords": ["kubernetes"], "interval_minutes": 30},
    )
    await client.put(
        f"/api/v1/profiles/{profile_b['id']}/search-config",
        json={"keywords": ["vapt", "burp"], "interval_minutes": 60},
    )

    cfg_a = (await client.get(f"/api/v1/profiles/{profile_a['id']}/search-config")).json()
    cfg_b = (await client.get(f"/api/v1/profiles/{profile_b['id']}/search-config")).json()
    assert cfg_a["keywords"] == ["kubernetes"]
    assert cfg_b["keywords"] == ["vapt", "burp"]
    assert cfg_a["id"] != cfg_b["id"]

    await client.post(f"/api/v1/profiles/{profile_a['id']}/discovery/run-now")
    logs_a = (await client.get(f"/api/v1/profiles/{profile_a['id']}/discovery/logs")).json()
    logs_b = (await client.get(f"/api/v1/profiles/{profile_b['id']}/discovery/logs")).json()
    assert len(logs_a) == 1
    assert logs_b == []
