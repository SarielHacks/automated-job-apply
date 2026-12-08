"""Aggregate dashboard metrics for the overview page."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.evaluation import ProfileJobEvaluation
from app.models.job import JobPosting
from app.models.job_import import JobImport
from app.models.profile import CandidateProfile
from app.schemas.dashboard import DashboardStats


def get_dashboard_stats(db: Session, profile_id: str | None = None) -> DashboardStats:
    active_profiles = db.scalar(
        select(func.count()).select_from(CandidateProfile).where(CandidateProfile.is_active.is_(True))
    ) or 0
    canonical_jobs = db.scalar(select(func.count()).select_from(JobPosting)) or 0

    evaluations_query = select(func.count()).select_from(ProfileJobEvaluation)
    if profile_id:
        evaluations_query = evaluations_query.where(ProfileJobEvaluation.profile_id == profile_id)
    evaluations = db.scalar(evaluations_query) or 0

    unreviewed_imports = db.scalar(
        select(func.count())
        .select_from(JobImport)
        .where(
            JobImport.review_status == "unreviewed",
            JobImport.confirmed_at.is_(None),
        )
    ) or 0
    reviewed_imports = db.scalar(
        select(func.count())
        .select_from(JobImport)
        .where(
            JobImport.review_status == "reviewed",
            JobImport.confirmed_at.is_(None),
        )
    ) or 0
    confirmed_imports = db.scalar(
        select(func.count()).select_from(JobImport).where(JobImport.review_status == "confirmed")
    ) or 0

    # Pending = unconfirmed imports still in the review pipeline.
    pending_total = db.scalar(
        select(func.count())
        .select_from(JobImport)
        .where(
            JobImport.confirmed_at.is_(None),
            JobImport.review_status.in_(("unreviewed", "reviewed")),
        )
    ) or 0

    return DashboardStats(
        active_profiles=int(active_profiles),
        canonical_jobs=int(canonical_jobs),
        evaluations=int(evaluations),
        pending_imports=int(pending_total),
        unreviewed_imports=int(unreviewed_imports),
        reviewed_imports=int(reviewed_imports),
        confirmed_imports=int(confirmed_imports),
    )
