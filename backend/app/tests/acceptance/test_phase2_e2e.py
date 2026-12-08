"""Phase 2 end-to-end acceptance suite (mocked HTTP / Gmail — no live network)."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.connectors.base import DiscoveredJob
from app.models.evaluation import ProfileJobEvaluation
from app.models.job import JobPosting
from app.models.job_import import JobImport
from app.services import discovery_service, gmail_oauth_service
from app.services.scheduler_service import SchedulerService, job_id_for_profile, scheduler_service


async def _create_profile(
    client: httpx.AsyncClient,
    *,
    name: str,
    profile_name: str,
    roles: list[str],
    skills: list[str],
) -> dict:
    response = await client.post(
        "/api/v1/profiles",
        json={
            "name": name,
            "profile_name": profile_name,
            "target_roles": roles,
            "core_skills": skills,
            "experience_min": 3,
            "experience_max": 8,
            "location_preferences": ["Remote"],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _job(
    title: str,
    *,
    company: str = "Acme",
    skills: list[str] | None = None,
    location: str = "Remote",
    work_mode: str = "remote",
    source_job_id: str | None = None,
    applicant_count: int | None = 22,
) -> DiscoveredJob:
    sid = source_job_id or f"src:{company}:{title.replace(' ', '-').lower()}"
    return DiscoveredJob(
        source_job_id=sid,
        canonical_url=f"https://jobs.example.com/{sid}",
        company_name=company,
        job_title=title,
        location=location,
        work_mode=work_mode,
        required_skills=skills or ["AWS", "Kubernetes", "Python"],
        preferred_skills=["Terraform"],
        job_description=f"{title} at {company}. Skills: {', '.join(skills or ['AWS', 'Kubernetes'])}.",
        posting_date=datetime.now(timezone.utc).date().isoformat(),
        applicant_count=applicant_count,
        raw_payload={"title": title},
    )


@pytest.mark.asyncio
async def test_phase2_dual_profile_discovery_priority_and_scheduler_lifecycle(
    client: httpx.AsyncClient,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1) Dual profiles with distinct search rules.
    profile_a = await _create_profile(
        client,
        name="Godson Vincent",
        profile_name="DevOps/Cloud",
        roles=["DevOps Engineer", "Platform Engineer"],
        skills=["AWS", "Kubernetes", "Terraform", "Python", "CI/CD"],
    )
    profile_b = await _create_profile(
        client,
        name="Jeslin Elsa Shaiju",
        profile_name="Cybersecurity/VAPT",
        roles=["VAPT Engineer", "Security Analyst"],
        skills=["VAPT", "Burp Suite", "OWASP", "Python", "Nmap"],
    )

    cfg_a = await client.put(
        f"/api/v1/profiles/{profile_a['id']}/search-config",
        json={
            "keywords": ["DevOps", "Platform", "Kubernetes"],
            "locations": ["Remote", "Bangalore"],
            "work_modes": ["remote", "hybrid"],
            "interval_minutes": 30,
            "min_match_score": 35.0,
        },
    )
    assert cfg_a.status_code == 200
    assert cfg_a.json()["interval_minutes"] == 30

    cfg_b = await client.put(
        f"/api/v1/profiles/{profile_b['id']}/search-config",
        json={
            "keywords": ["VAPT", "Cybersecurity", "Security"],
            "locations": ["Remote"],
            "work_modes": ["remote"],
            "interval_minutes": 60,
            "min_match_score": 30.0,
        },
    )
    assert cfg_b.status_code == 200

    # 2) Register multi-source discovery catalog + mocked Gmail OAuth tokens.
    for payload in (
        {
            "source_type": "ashby_board",
            "name": "Ashby - Linear",
            "identifier": "linear",
            "is_active": True,
        },
        {
            "source_type": "greenhouse_board",
            "name": "Greenhouse - Acme",
            "identifier": "acme",
            "is_active": True,
        },
        {
            "source_type": "portal_feed",
            "name": "Infopark Feed",
            "identifier": "https://example.com/jobs.json",
            "is_active": True,
        },
        {
            "source_type": "gmail_alerts",
            "name": "LinkedIn Job Alerts",
            "identifier": "from:jobs-listings@linkedin.com",
            "is_active": True,
        },
    ):
        created = await client.post("/api/v1/discovery/sources", json=payload)
        assert created.status_code == 201, created.text

    gmail_oauth_service._write_token_json(
        profile_a["id"],
        {
            "token": "ya29.a-access",
            "refresh_token": "1//refresh-a",
            "token_uri": "https://oauth2.googleapis.com/token",
            "client_id": "test-client-id",
            "client_secret": "test-client-secret",
            "scopes": ["https://www.googleapis.com/auth/gmail.readonly"],
            "expiry": "2099-01-01T00:00:00+00:00",
            "email": "godson@example.com",
        },
    )
    gmail_status = await client.get(f"/api/v1/profiles/{profile_a['id']}/gmail/status")
    assert gmail_status.status_code == 200
    assert gmail_status.json()["connected"] is True

    shared_devops = _job(
        "DevOps Engineer",
        company="SharedCo",
        skills=["AWS", "Kubernetes", "Python", "Terraform"],
        source_job_id="shared:devops-1",
        applicant_count=18,
    )
    # Matches Profile A ("Platform") and Profile B ("Security") → reuse on second profile run.
    shared_security_platform = _job(
        "Platform Security Engineer",
        company="SharedSec",
        skills=["Python", "OWASP", "Kubernetes", "Security"],
        source_job_id="shared:platform-sec-1",
        applicant_count=28,
    )
    cyber_only = _job(
        "VAPT Engineer",
        company="SecureCo",
        skills=["VAPT", "Burp Suite", "OWASP", "Python"],
        source_job_id="secure:vapt-1",
        applicant_count=40,
    )
    sales_noise = _job(
        "Account Executive",
        company="NoiseCo",
        skills=["Salesforce"],
        location="Austin",
        work_mode="onsite",
        source_job_id="noise:sales-1",
    )

    def _catalog_for(source) -> list[DiscoveredJob]:  # noqa: ANN001
        if source.source_type == "ashby_board":
            return [shared_devops, sales_noise]
        if source.source_type == "greenhouse_board":
            return [shared_devops, shared_security_platform]
        if source.source_type == "portal_feed":
            return [cyber_only]
        if source.source_type == "gmail_alerts":
            return [
                DiscoveredJob(
                    source_job_id="gmail:msg-devops",
                    canonical_url="https://www.linkedin.com/jobs/view/9001",
                    company_name="MailCo",
                    job_title="Platform Engineer",
                    location="Remote",
                    work_mode="remote",
                    required_skills=["Kubernetes", "AWS", "Python"],
                    job_description="Platform / DevOps Kubernetes AWS CI/CD",
                    posting_date=datetime.now(timezone.utc).date().isoformat(),
                    applicant_count=12,
                    raw_payload={"gmail_message_id": "msg-devops"},
                )
            ]
        return []

    def _fake_fetch(source, db=None, profile_id=None):  # noqa: ANN001
        return _catalog_for(source)

    monkeypatch.setattr(discovery_service, "fetch_jobs_for_source", _fake_fetch)

    # 3) Profile A discovery — DevOps jobs in, Cybersecurity noise filtered by keywords.
    run_a = await client.post(f"/api/v1/profiles/{profile_a['id']}/discovery/run-now")
    assert run_a.status_code == 200, run_a.text
    body_a = run_a.json()
    assert body_a["status"] == "completed"
    assert body_a["jobs_fetched"] >= 4
    assert body_a["jobs_new"] >= 2  # shared devops + gmail platform (+ maybe portal filtered out)

    jobs = list(db.scalars(select(JobPosting)).all())
    titles_a = {job.job_title for job in jobs}
    assert "DevOps Engineer" in titles_a
    assert "Platform Security Engineer" in titles_a
    assert "Account Executive" not in titles_a  # filtered for Profile A
    # Portal cyber job should not match DevOps keywords.
    assert "VAPT Engineer" not in titles_a

    evals_a = list(
        db.scalars(
            select(ProfileJobEvaluation).where(ProfileJobEvaluation.profile_id == profile_a["id"])
        ).all()
    )
    assert len(evals_a) >= 1
    assert all(e.priority_score is not None for e in evals_a)
    assert all(e.priority_tier in {"very_high", "high", "medium", "lower"} for e in evals_a)
    assert all(e.priority_breakdown is not None for e in evals_a)
    imports_count = db.scalar(select(func.count()).select_from(JobImport)) or 0
    assert imports_count >= len(evals_a)

    job_count_after_a = db.scalar(select(func.count()).select_from(JobPosting)) or 0

    # 4) Profile B discovery on overlapping sources — reuse shared JobPosting, create cyber jobs.
    run_b = await client.post(f"/api/v1/profiles/{profile_b['id']}/discovery/run-now")
    assert run_b.status_code == 200, run_b.text
    body_b = run_b.json()
    assert body_b["status"] == "completed"
    assert body_b["jobs_duplicate"] >= 1  # Platform Security Engineer reused
    assert body_b["jobs_new"] >= 1  # VAPT Engineer created

    jobs_after_b = list(db.scalars(select(JobPosting)).all())
    titles_b_global = {job.job_title for job in jobs_after_b}
    assert "VAPT Engineer" in titles_b_global
    # Overlapping postings reused (no second copy).
    assert len([job for job in jobs_after_b if job.job_title == "DevOps Engineer"]) == 1
    assert len([job for job in jobs_after_b if job.job_title == "Platform Security Engineer"]) == 1

    evals_b = list(
        db.scalars(
            select(ProfileJobEvaluation).where(ProfileJobEvaluation.profile_id == profile_b["id"])
        ).all()
    )
    assert len(evals_b) >= 1
    assert all(e.profile_id == profile_b["id"] for e in evals_b)
    cyber_jobs = [job for job in jobs_after_b if job.job_title == "VAPT Engineer"]
    assert len(cyber_jobs) == 1
    cyber_eval_a = db.scalar(
        select(ProfileJobEvaluation).where(
            ProfileJobEvaluation.profile_id == profile_a["id"],
            ProfileJobEvaluation.job_id == cyber_jobs[0].id,
        )
    )
    assert cyber_eval_a is None
    # Shared security platform evaluated for B without duplicating the JobPosting.
    shared_sec = next(job for job in jobs_after_b if job.job_title == "Platform Security Engineer")
    assert (
        db.scalar(
            select(func.count())
            .select_from(ProfileJobEvaluation)
            .where(
                ProfileJobEvaluation.job_id == shared_sec.id,
                ProfileJobEvaluation.profile_id == profile_b["id"],
            )
        )
        or 0
    ) == 1

    # 5) Re-run Profile A with one failing source + unchanged listings → partial_error, dupes only.
    def _fake_fetch_partial(source, db=None, profile_id=None):  # noqa: ANN001
        if source.source_type == "ashby_board":
            raise RuntimeError("Ashby board unavailable")
        return _catalog_for(source)

    monkeypatch.setattr(discovery_service, "fetch_jobs_for_source", _fake_fetch_partial)
    evals_a_before = db.scalar(
        select(func.count())
        .select_from(ProfileJobEvaluation)
        .where(ProfileJobEvaluation.profile_id == profile_a["id"])
    ) or 0
    jobs_before_rerun = db.scalar(select(func.count()).select_from(JobPosting)) or 0

    rerun_a = await client.post(f"/api/v1/profiles/{profile_a['id']}/discovery/run-now")
    assert rerun_a.status_code == 200
    rerun_body = rerun_a.json()
    assert rerun_body["status"] == "partial_error"
    assert rerun_body["jobs_new"] == 0
    assert rerun_body["jobs_duplicate"] > 0
    assert rerun_body["error_message"] and "Ashby board unavailable" in rerun_body["error_message"]
    assert (db.scalar(select(func.count()).select_from(JobPosting)) or 0) == jobs_before_rerun
    assert (
        db.scalar(
            select(func.count())
            .select_from(ProfileJobEvaluation)
            .where(ProfileJobEvaluation.profile_id == profile_a["id"])
        )
        or 0
    ) == evals_a_before

    # Dashboard Phase 2 telemetry.
    stats = await client.get("/api/v1/dashboard/stats")
    assert stats.status_code == 200
    stats_body = stats.json()
    assert stats_body["canonical_jobs"] >= job_count_after_a
    assert "high_priority_opportunities" in stats_body
    assert "active_discovery_schedules" in stats_body
    assert "jobs_discovered_today" in stats_body
    assert stats_body["jobs_discovered_today"] >= 1

    # 6) Scheduler lifecycle + survival across SchedulerService re-init.
    started = await client.post(f"/api/v1/profiles/{profile_a['id']}/scheduler/start")
    assert started.status_code == 200
    assert started.json()["is_enabled"] is True
    assert started.json()["is_paused"] is False
    assert started.json()["next_run_at"] is not None
    assert scheduler_service.scheduler.get_job(job_id_for_profile(profile_a["id"])) is not None

    paused = await client.post(f"/api/v1/profiles/{profile_a['id']}/scheduler/pause")
    assert paused.status_code == 200
    assert paused.json()["is_paused"] is True
    assert paused.json()["is_enabled"] is True
    assert paused.json()["next_run_at"] is None

    resumed = await client.post(f"/api/v1/profiles/{profile_a['id']}/scheduler/resume")
    assert resumed.status_code == 200
    assert resumed.json()["is_paused"] is False
    assert resumed.json()["next_run_at"] is not None

    # Fresh scheduler instance restores enabled schedules from SQLite.
    scheduler_service.reset_for_tests()
    restored = SchedulerService()
    restored.ensure_running()
    restored.restore_enabled_schedules()
    assert restored.scheduler.get_job(job_id_for_profile(profile_a["id"])) is not None
    restored.shutdown(wait=False)

    # Re-bind global singleton used by the app for subsequent requests.
    scheduler_service.ensure_running()
    scheduler_service.restore_enabled_schedules()

    stopped = await client.post(f"/api/v1/profiles/{profile_a['id']}/scheduler/stop")
    assert stopped.status_code == 200
    assert stopped.json()["is_enabled"] is False
    assert stopped.json()["next_run_at"] is None
    assert scheduler_service.scheduler.get_job(job_id_for_profile(profile_a["id"])) is None
