"""Canonical JobPosting create/list helpers."""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.base import utcnow
from app.models.evaluation import ProfileJobEvaluation
from app.models.job import JobPosting
from app.utils.hashing import job_content_hash
from app.utils.text_normalization import canonicalize_url


class JobNotFoundError(LookupError):
    pass


class JobServiceError(ValueError):
    pass


def get_job(db: Session, job_id: str) -> JobPosting:
    job = db.get(JobPosting, job_id)
    if job is None:
        raise JobNotFoundError(f"Job '{job_id}' was not found.")
    return job


def list_jobs(db: Session) -> list[JobPosting]:
    return list(db.scalars(select(JobPosting).order_by(JobPosting.created_at.desc())).all())


def evaluation_counts_by_job(db: Session) -> dict[str, int]:
    rows = db.execute(
        select(ProfileJobEvaluation.job_id, func.count())
        .group_by(ProfileJobEvaluation.job_id)
    ).all()
    return {str(job_id): int(count) for job_id, count in rows}


def create_job_posting(
    db: Session,
    *,
    company_name: str,
    job_title: str,
    location: str | None = None,
    experience_required: str | None = None,
    required_skills: list[str] | None = None,
    preferred_skills: list[str] | None = None,
    education: str | None = None,
    salary_range: str | None = None,
    employment_type: str | None = None,
    job_description: str | None = None,
    recruiter_email: str | None = None,
    posting_date: str | None = None,
    canonical_url: str | None = None,
    source_job_id: str | None = None,
    applicant_count: int | None = None,
    applicant_count_is_estimate: bool = True,
) -> JobPosting:
    if not company_name or not job_title:
        raise JobServiceError("company_name and job_title are required to create a JobPosting.")
    canon = canonicalize_url(canonical_url)
    content_hash = job_content_hash(
        company_name=company_name,
        job_title=job_title,
        location=location,
        canonical_url=canon,
        source_job_id=source_job_id,
        required_skills=required_skills,
        job_description=job_description,
    )
    job = JobPosting(
        source_job_id=source_job_id,
        canonical_url=canon,
        company_name=company_name.strip(),
        job_title=job_title.strip(),
        location=location,
        experience_required=experience_required,
        required_skills=list(required_skills or []),
        preferred_skills=list(preferred_skills or []),
        education=education,
        salary_range=salary_range,
        employment_type=employment_type,
        job_description=job_description,
        recruiter_email=recruiter_email,
        posting_date=posting_date,
        applicant_count=applicant_count,
        applicant_count_is_estimate=bool(applicant_count_is_estimate),
        content_hash=content_hash,
        first_discovered_at=utcnow(),
        last_updated_at=utcnow(),
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def job_from_extraction_dict(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "company_name": data.get("company_name") or "Unknown Company",
        "job_title": data.get("job_title") or "Unknown Role",
        "location": data.get("location"),
        "experience_required": data.get("experience_required"),
        "required_skills": list(data.get("required_skills") or []),
        "preferred_skills": list(data.get("preferred_skills") or []),
        "education": data.get("education"),
        "salary_range": data.get("salary_range"),
        "employment_type": data.get("employment_type"),
        "job_description": data.get("job_description"),
        "recruiter_email": data.get("recruiter_email"),
        "posting_date": data.get("posting_date"),
        "canonical_url": data.get("canonical_url") or data.get("application_url"),
        "source_job_id": data.get("source_job_id"),
    }
