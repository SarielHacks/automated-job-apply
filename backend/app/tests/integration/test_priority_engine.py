"""Integration tests for priority recalculation and evaluation sorting."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy.orm import Session

from app.services import evaluation_service, job_service


async def _create_profile(client: AsyncClient, suffix: str, **extra) -> dict:
    payload = {
        "name": f"Candidate {suffix}",
        "profile_name": f"Profile {suffix}",
        "target_roles": ["DevOps Engineer"],
        "core_skills": ["AWS", "Kubernetes", "Terraform", "Python"],
        "experience_min": 3,
        "experience_max": 8,
        "location_preferences": ["Remote", "Bangalore"],
    }
    payload.update(extra)
    response = await client.post("/api/v1/profiles", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.asyncio
async def test_recalculate_priorities_updates_existing_profile_evaluations(
    client: AsyncClient, db: Session
) -> None:
    profile = await _create_profile(client, "prio-recalc")
    now = datetime.now(timezone.utc)
    job = job_service.create_job_posting(
        db,
        company_name="FreshCo",
        job_title="DevOps Engineer",
        location="Remote",
        experience_required="3-5 years",
        required_skills=["AWS", "Kubernetes"],
        preferred_skills=["Terraform"],
        job_description="Remote DevOps",
        posting_date=(now - timedelta(days=20)).isoformat(),
        applicant_count=40,
        applicant_count_is_estimate=True,
    )
    evaluation, created = evaluation_service.create_or_get_evaluation(
        db, profile_id=profile["id"], job_id=job.id
    )
    assert created is True
    old_score = evaluation.priority_score
    old_tier = evaluation.priority_tier

    # Make the posting freshly competitive and recalculate.
    job.posting_date = now.isoformat()
    job.applicant_count = 15
    db.add(job)
    db.commit()

    response = await client.post(
        f"/api/v1/profiles/{profile['id']}/evaluations/recalculate-priorities"
    )
    assert response.status_code == 200, response.text
    rows = response.json()
    assert len(rows) == 1
    assert rows[0]["priority_score"] >= old_score
    assert rows[0]["priority_tier"] in {"very_high", "high", "medium", "lower"}
    assert rows[0]["priority_breakdown"]["factors"]["freshness_score"] == 100.0
    assert rows[0]["applicant_count"] == 15
    assert rows[0]["applicant_count_is_estimate"] is True

    db.refresh(evaluation)
    assert evaluation.priority_score == rows[0]["priority_score"]
    assert evaluation.priority_tier == rows[0]["priority_tier"]
    assert evaluation.priority_tier != old_tier or evaluation.priority_score != old_score


@pytest.mark.asyncio
async def test_evaluations_endpoint_sorts_by_priority_score_descending(
    client: AsyncClient, db: Session
) -> None:
    profile = await _create_profile(client, "prio-sort")
    now = datetime.now(timezone.utc)

    high = job_service.create_job_posting(
        db,
        company_name="Alpha",
        job_title="DevOps Engineer",
        location="Remote",
        experience_required="3-5 years",
        required_skills=["AWS", "Kubernetes", "Terraform", "Python"],
        preferred_skills=[],
        job_description="Remote",
        posting_date=now.isoformat(),
        applicant_count=20,
    )
    low = job_service.create_job_posting(
        db,
        company_name="Beta",
        job_title="DevOps Engineer",
        location="Onsite Only Factory",
        experience_required="10+ years",
        required_skills=["COBOL"],
        preferred_skills=[],
        job_description="Onsite factory role",
        posting_date=(now - timedelta(days=30)).isoformat(),
        applicant_count=500,
    )
    evaluation_service.create_or_get_evaluation(db, profile_id=profile["id"], job_id=high.id)
    evaluation_service.create_or_get_evaluation(db, profile_id=profile["id"], job_id=low.id)

    response = await client.get(f"/api/v1/profiles/{profile['id']}/evaluations")
    assert response.status_code == 200, response.text
    rows = response.json()
    assert len(rows) == 2
    scores = [row["priority_score"] for row in rows]
    assert scores == sorted(scores, reverse=True)
    assert rows[0]["job_id"] == high.id

    filtered = await client.get(
        f"/api/v1/profiles/{profile['id']}/evaluations",
        params={"priority_tier": rows[0]["priority_tier"]},
    )
    assert filtered.status_code == 200
    assert all(row["priority_tier"] == rows[0]["priority_tier"] for row in filtered.json())
