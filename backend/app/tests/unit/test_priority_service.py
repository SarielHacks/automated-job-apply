"""Deterministic unit tests for the Milestone 2D priority engine."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models.job import JobPosting
from app.models.profile import CandidateProfile
from app.services.priority_service import calculate_job_priority


def _profile(**kwargs) -> CandidateProfile:
    defaults = {
        "id": "profile-1",
        "name": "Alex",
        "profile_name": "DevOps",
        "target_roles": ["DevOps Engineer"],
        "core_skills": ["AWS", "Kubernetes", "Terraform"],
        "experience_min": 3,
        "experience_max": 7,
        "location_preferences": ["Remote", "Bangalore"],
    }
    defaults.update(kwargs)
    return CandidateProfile(**defaults)


def _job(**kwargs) -> JobPosting:
    now = datetime.now(timezone.utc)
    defaults = {
        "id": "job-1",
        "company_name": "Acme",
        "job_title": "DevOps Engineer",
        "location": "Remote",
        "experience_required": "3-5 years",
        "required_skills": ["AWS", "Kubernetes"],
        "preferred_skills": ["Terraform"],
        "job_description": "Remote DevOps role",
        "posting_date": now.date().isoformat(),
        "applicant_count": 20,
        "applicant_count_is_estimate": True,
        "content_hash": "hash-1",
        "first_discovered_at": now,
        "last_updated_at": now,
    }
    defaults.update(kwargs)
    return JobPosting(**defaults)


def test_priority_ranks_low_applicant_fresh_job_higher_than_crowded_stale_job() -> None:
    profile = _profile()
    now = datetime.now(timezone.utc)
    fresh = _job(
        id="fresh",
        applicant_count=25,
        posting_date=(now - timedelta(hours=6)).isoformat(),
        first_discovered_at=now - timedelta(hours=6),
    )
    crowded = _job(
        id="crowded",
        applicant_count=400,
        posting_date=(now - timedelta(days=20)).isoformat(),
        first_discovered_at=now - timedelta(days=20),
    )
    fresh_result = calculate_job_priority(fresh, profile, match_score=82.0, now=now)
    crowded_result = calculate_job_priority(crowded, profile, match_score=82.0, now=now)
    assert fresh_result.priority_score > crowded_result.priority_score
    assert fresh_result.priority_tier in {"very_high", "high"}
    assert crowded_result.priority_score < fresh_result.priority_score


def test_priority_handles_unknown_applicant_count_and_unknown_date_neutrally() -> None:
    from app.services.priority_service import freshness_score

    profile = _profile()
    job = _job(applicant_count=None, posting_date=None)
    result = calculate_job_priority(job, profile, match_score=70.0)
    assert result.priority_breakdown["factors"]["competition_score"] == 65.0
    assert "unknown_applicant_count_neutral" in result.priority_breakdown["factors"]["competition_label"]

    score, label, age = freshness_score(posting_date=None, first_discovered_at=None)
    assert score == 60.0
    assert label == "unknown_date_neutral"
    assert age is None


def test_applicant_count_does_not_override_poor_skill_match() -> None:
    """Business Rule 7: estimate applicant counts influence but never solely decide priority."""
    profile = _profile()
    now = datetime.now(timezone.utc)
    poor_match_low_competition = _job(
        id="poor",
        applicant_count=10,
        applicant_count_is_estimate=True,
        posting_date=now.isoformat(),
    )
    strong_match_crowded = _job(
        id="strong",
        applicant_count=320,
        applicant_count_is_estimate=True,
        posting_date=now.isoformat(),
    )
    poor = calculate_job_priority(poor_match_low_competition, profile, match_score=25.0, now=now)
    strong = calculate_job_priority(strong_match_crowded, profile, match_score=90.0, now=now)
    assert strong.priority_score > poor.priority_score
    assert poor.priority_breakdown["applicant_count_is_estimate"] is True
    assert "estimate" in (poor.priority_breakdown.get("estimate_note") or "").lower()


def test_location_and_work_mode_alignment_boosts_priority() -> None:
    now = datetime.now(timezone.utc)
    remote_profile = _profile(location_preferences=["Remote"])
    onsite_profile = _profile(location_preferences=["New York"])
    remote_job = _job(
        location="Remote — US",
        job_description="Fully remote role",
        posting_date=now.isoformat(),
        applicant_count=80,
    )
    aligned = calculate_job_priority(remote_job, remote_profile, match_score=75.0, now=now)
    mismatched = calculate_job_priority(remote_job, onsite_profile, match_score=75.0, now=now)
    assert aligned.priority_score > mismatched.priority_score
    assert aligned.priority_breakdown["factors"]["location_score"] >= 85.0
    assert mismatched.priority_breakdown["factors"]["location_score"] <= 40.0
