"""Two-tier duplicate detection for canonical jobs and profile evaluations."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Optional

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.application import Application
from app.models.evaluation import ProfileJobEvaluation
from app.models.job import JobPosting
from app.utils.text_normalization import (
    canonicalize_url,
    fuzzy_match_key,
    normalize_company_name,
    normalize_job_title,
)

DEFAULT_FUZZY_THRESHOLD = 85.0


def fuzzy_threshold() -> float:
    raw = os.environ.get("JOB_FUZZY_THRESHOLD")
    if not raw:
        return DEFAULT_FUZZY_THRESHOLD
    try:
        return float(raw)
    except ValueError:
        return DEFAULT_FUZZY_THRESHOLD


@dataclass
class DuplicateMatch:
    job: JobPosting
    match_type: str  # source_job_id | canonical_url | fuzzy
    score: float
    detail: str


@dataclass
class ProfileDuplicateState:
    evaluation: Optional[ProfileJobEvaluation]
    application: Optional[Application]


def find_global_duplicate(
    db: Session,
    *,
    company_name: str,
    job_title: str,
    location: str | None = None,
    canonical_url: str | None = None,
    source_job_id: str | None = None,
) -> DuplicateMatch | None:
    """Tier 1: find an existing canonical JobPosting."""
    if source_job_id:
        existing = db.scalar(select(JobPosting).where(JobPosting.source_job_id == source_job_id))
        if existing is not None:
            return DuplicateMatch(
                job=existing,
                match_type="source_job_id",
                score=100.0,
                detail=f"Exact source_job_id match: {source_job_id}",
            )

    canon = canonicalize_url(canonical_url)
    if canon:
        existing = db.scalar(select(JobPosting).where(JobPosting.canonical_url == canon))
        if existing is not None:
            return DuplicateMatch(
                job=existing,
                match_type="canonical_url",
                score=100.0,
                detail=f"Exact canonical_url match: {canon}",
            )

    threshold = fuzzy_threshold()
    probe = fuzzy_match_key(company_name, job_title)
    best: DuplicateMatch | None = None
    for job in db.scalars(select(JobPosting)).all():
        candidate = fuzzy_match_key(job.company_name, job.job_title)
        score = float(fuzz.token_sort_ratio(probe, candidate))
        if score < threshold:
            continue
        # Location as supporting signal: if both present and clearly different, require higher score.
        if location and job.location:
            loc_score = float(
                fuzz.token_sort_ratio(location.lower().strip(), job.location.lower().strip())
            )
            if loc_score < 60 and score < 95:
                continue
        if best is None or score > best.score:
            best = DuplicateMatch(
                job=job,
                match_type="fuzzy",
                score=score,
                detail=(
                    f"Fuzzy match {score:.1f} on "
                    f"'{normalize_company_name(company_name)} + {normalize_job_title(job_title)}'"
                ),
            )
    return best


def find_profile_duplicate_state(
    db: Session,
    *,
    profile_id: str,
    job_id: str,
) -> ProfileDuplicateState:
    """Tier 2: existing evaluation/application for this profile + job."""
    evaluation = db.scalar(
        select(ProfileJobEvaluation).where(
            ProfileJobEvaluation.profile_id == profile_id,
            ProfileJobEvaluation.job_id == job_id,
        )
    )
    application = None
    if evaluation is not None:
        application = db.scalar(
            select(Application).where(Application.evaluation_id == evaluation.id)
        )
    return ProfileDuplicateState(evaluation=evaluation, application=application)


def duplicate_warning_payload(
    match: DuplicateMatch,
    profile_state: ProfileDuplicateState,
) -> dict[str, Any]:
    return {
        "duplicate_detected": True,
        "match_type": match.match_type,
        "match_score": match.score,
        "match_detail": match.detail,
        "existing_job": {
            "id": match.job.id,
            "company_name": match.job.company_name,
            "job_title": match.job.job_title,
            "location": match.job.location,
            "canonical_url": match.job.canonical_url,
            "source_job_id": match.job.source_job_id,
        },
        "existing_evaluation": (
            {
                "id": profile_state.evaluation.id,
                "match_score": profile_state.evaluation.match_score,
                "eligibility_status": profile_state.evaluation.eligibility_status,
            }
            if profile_state.evaluation
            else None
        ),
        "existing_application": (
            {
                "id": profile_state.application.id,
                "application_status": profile_state.application.application_status,
            }
            if profile_state.application
            else None
        ),
    }
