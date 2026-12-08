"""Milestone 2B board/portal discovery orchestrator tests (mocked HTTP)."""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.connectors.base import DiscoveredJob
from app.models.evaluation import ProfileJobEvaluation
from app.models.job import JobPosting
from app.models.job_import import JobImport
from app.services import discovery_service
from app.utils.url_security import UnsafeUrlError


async def _profile(client: httpx.AsyncClient, name: str, profile_name: str, skills: list[str]) -> dict:
    response = await client.post(
        "/api/v1/profiles",
        json={
            "name": name,
            "profile_name": profile_name,
            "target_roles": [profile_name, "DevOps Engineer"],
            "core_skills": skills,
            "location_preferences": ["Remote"],
        },
    )
    assert response.status_code == 201
    return response.json()


def _job(title: str, *, location: str = "Remote", work_mode: str = "remote", company: str = "Acme") -> DiscoveredJob:
    return DiscoveredJob(
        source_job_id=f"greenhouse:acme:{title.replace(' ', '-').lower()}",
        canonical_url=f"https://boards.greenhouse.io/acme/jobs/{title.replace(' ', '-').lower()}",
        company_name=company,
        job_title=title,
        location=location,
        work_mode=work_mode,
        required_skills=["AWS", "Kubernetes", "Python"],
        preferred_skills=["Terraform"],
        job_description=f"{title} role involving AWS Kubernetes Python CI/CD.",
        posting_date="2026-01-01",
        raw_payload={"title": title},
    )


def test_job_matches_filters_keywords_locations_work_modes() -> None:
    devops = _job("DevOps Engineer")
    sales = _job("Account Executive", location="New York", work_mode="onsite")
    assert discovery_service.job_matches_filters(
        devops,
        keywords=["devops"],
        locations=["Remote"],
        work_modes=["remote", "hybrid"],
    )
    assert not discovery_service.job_matches_filters(
        sales,
        keywords=["devops"],
        locations=["Remote"],
        work_modes=["remote"],
    )


def test_greenhouse_board_listing_normalizes_discovered_jobs(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.connectors import greenhouse

    class _Resp:
        status_code = 200

        def json(self):
            return {
                "jobs": [
                    {
                        "id": 101,
                        "title": "DevOps Engineer",
                        "absolute_url": "https://boards.greenhouse.io/acme/jobs/101",
                        "location": {"name": "Remote"},
                        "content": "<p>AWS Kubernetes Python</p>",
                        "updated_at": "2026-01-02",
                    }
                ]
            }

    monkeypatch.setattr(greenhouse, "safe_http_get", lambda url: _Resp())
    jobs = greenhouse.list_greenhouse_board_jobs("acme")
    assert len(jobs) == 1
    assert jobs[0].source_job_id == "greenhouse:acme:101"
    assert jobs[0].job_title == "DevOps Engineer"
    assert jobs[0].work_mode == "remote"
    assert "AWS" in (jobs[0].job_description or "")


def test_portal_feed_json_and_ssrf_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.connectors import portal_feed

    class _Resp:
        status_code = 200
        headers = {"content-type": "application/json"}
        text = "[]"

        def json(self):
            return {
                "jobs": [
                    {
                        "id": "p1",
                        "title": "Platform Engineer",
                        "company": "Infopark",
                        "location": "Kochi",
                        "description": "Kubernetes platform role",
                        "url": "https://example.com/jobs/p1",
                        "work_mode": "hybrid",
                    }
                ]
            }

    monkeypatch.setattr(portal_feed, "safe_http_get", lambda url: _Resp())
    jobs = portal_feed.list_portal_feed_jobs("https://example.com/feed.json")
    assert len(jobs) == 1
    assert jobs[0].company_name == "Infopark"
    assert jobs[0].work_mode == "hybrid"

    from app.utils.url_security import validate_url_safety

    with pytest.raises(UnsafeUrlError):
        validate_url_safety("http://127.0.0.1/feed.json")
    with pytest.raises(UnsafeUrlError):
        # Unpatched real fetch path must reject loopback before requesting.
        from app.utils import url_security

        url_security.safe_http_get("http://127.0.0.1/feed.json")


async def test_discovery_orchestrator_dedupes_and_creates_evaluations(
    client: httpx.AsyncClient,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    profile = await _profile(client, "Godson Vincent", "DevOps/Cloud", ["AWS", "Kubernetes", "Python"])
    source = await client.post(
        "/api/v1/discovery/sources",
        json={
            "source_type": "greenhouse_board",
            "name": "Greenhouse Acme",
            "identifier": "acme",
            "is_active": True,
        },
    )
    assert source.status_code == 201

    await client.put(
        f"/api/v1/profiles/{profile['id']}/search-config",
        json={
            "keywords": ["DevOps", "Platform"],
            "locations": ["Remote"],
            "work_modes": ["remote", "hybrid"],
            "min_match_score": 40.0,
        },
    )

    listings = [
        _job("DevOps Engineer"),
        _job("Sales Manager", location="Austin", work_mode="onsite"),  # filtered out
    ]

    def _fake_fetch(src, db=None, profile_id=None):  # noqa: ANN001
        assert src.identifier == "acme"
        return listings

    monkeypatch.setattr(discovery_service, "fetch_jobs_for_source", _fake_fetch)

    first = await client.post(f"/api/v1/profiles/{profile['id']}/discovery/run-now")
    assert first.status_code == 200
    body = first.json()
    assert body["status"] == "completed"
    assert body["jobs_fetched"] == 2
    assert body["jobs_new"] == 1
    assert body["jobs_duplicate"] == 0
    assert (db.scalar(select(func.count()).select_from(JobPosting)) or 0) == 1
    assert (db.scalar(select(func.count()).select_from(ProfileJobEvaluation)) or 0) == 1
    assert (db.scalar(select(func.count()).select_from(JobImport)) or 0) == 1
    import_row = db.scalar(select(JobImport))
    assert import_row is not None
    assert import_row.source_type == "ats"
    assert import_row.job_id is not None
    assert import_row.review_status == "confirmed"

    # Second run should reuse the canonical job.
    second = await client.post(f"/api/v1/profiles/{profile['id']}/discovery/run-now")
    assert second.status_code == 200
    assert second.json()["jobs_new"] == 0
    assert second.json()["jobs_duplicate"] == 1
    assert (db.scalar(select(func.count()).select_from(JobPosting)) or 0) == 1
    assert (db.scalar(select(func.count()).select_from(ProfileJobEvaluation)) or 0) == 1


async def test_discovery_partial_error_when_one_source_fails(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    profile = await _profile(client, "Godson Vincent", "DevOps/Cloud", ["AWS", "Python"])
    await client.post(
        "/api/v1/discovery/sources",
        json={"source_type": "ashby_board", "name": "Good", "identifier": "good", "is_active": True},
    )
    await client.post(
        "/api/v1/discovery/sources",
        json={"source_type": "lever_board", "name": "Bad", "identifier": "bad", "is_active": True},
    )
    await client.put(
        f"/api/v1/profiles/{profile['id']}/search-config",
        json={"keywords": ["DevOps"], "locations": ["Remote"], "work_modes": ["remote"], "min_match_score": 30},
    )

    def _fake_fetch(src, db=None, profile_id=None):  # noqa: ANN001
        if src.identifier == "bad":
            raise RuntimeError("board unavailable")
        return [_job("DevOps Engineer", company="GoodCo")]

    monkeypatch.setattr(discovery_service, "fetch_jobs_for_source", _fake_fetch)
    run = await client.post(f"/api/v1/profiles/{profile['id']}/discovery/run-now")
    assert run.status_code == 200
    payload = run.json()
    assert payload["status"] == "partial_error"
    assert payload["jobs_new"] == 1
    assert payload["error_message"] and "board unavailable" in payload["error_message"]


async def test_discovery_includes_gmail_sources_in_2c(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    profile = await _profile(client, "Jeslin Elsa Shaiju", "Cybersecurity/VAPT", ["VAPT", "Burp"])
    await client.post(
        "/api/v1/discovery/sources",
        json={
            "source_type": "gmail_alerts",
            "name": "LinkedIn Alerts",
            "identifier": "label:jobs",
            "is_active": True,
        },
    )
    called = {"n": 0}

    def _fake_fetch(src, db=None, profile_id=None):  # noqa: ANN001
        called["n"] += 1
        assert src.source_type == "gmail_alerts"
        assert profile_id == profile["id"]
        return [
            DiscoveredJob(
                source_job_id="gmail:msg1:abc",
                canonical_url="https://www.linkedin.com/jobs/view/1",
                company_name="SecureCo",
                job_title="VAPT Engineer",
                location="Remote",
                work_mode="remote",
                required_skills=["VAPT"],
                job_description="VAPT Burp Suite assessments",
                raw_payload={"gmail_message_id": "msg1"},
            )
        ]

    monkeypatch.setattr(discovery_service, "fetch_jobs_for_source", _fake_fetch)
    await client.put(
        f"/api/v1/profiles/{profile['id']}/search-config",
        json={"keywords": ["VAPT"], "locations": ["Remote"], "work_modes": ["remote"], "min_match_score": 20},
    )
    run = await client.post(f"/api/v1/profiles/{profile['id']}/discovery/run-now")
    assert run.status_code == 200
    assert called["n"] == 1
    assert run.json()["jobs_fetched"] == 1
    assert run.json()["jobs_new"] == 1
