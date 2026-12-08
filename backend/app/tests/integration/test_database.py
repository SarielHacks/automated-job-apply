"""Schema constraint tests for the Milestone 1A database."""

from __future__ import annotations

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import engine
from app.models import (
    Application,
    CandidateProfile,
    JobImport,
    JobPosting,
    ProfileJobEvaluation,
    ResumeVersion,
)


def _profile(name: str, profile_name: str) -> CandidateProfile:
    return CandidateProfile(
        name=name,
        profile_name=profile_name,
        target_roles=["DevOps"],
        core_skills=["Python"],
        location_preferences=["Remote"],
    )


def _job(company: str, title: str, content_hash: str) -> JobPosting:
    return JobPosting(
        company_name=company,
        job_title=title,
        required_skills=["Python"],
        preferred_skills=["SQL"],
        content_hash=content_hash,
    )


def _evaluation(profile_id: str, job_id: str) -> ProfileJobEvaluation:
    return ProfileJobEvaluation(
        profile_id=profile_id,
        job_id=job_id,
        match_score=80,
        match_reason="Skills overlap",
        matched_skills=["Python"],
        missing_skills=[],
        eligibility_status="eligible",
        priority_score=70,
        evaluation_status="completed",
    )


def test_job_import_allows_null_job_id(db: Session) -> None:
    columns = {column["name"]: column for column in inspect(engine).get_columns("job_imports")}
    assert columns["job_id"]["nullable"] is True

    job_import = JobImport(
        job_id=None,
        source_type="text",
        extraction_status="pending",
        review_status="unreviewed",
    )
    db.add(job_import)
    db.commit()
    db.refresh(job_import)

    assert job_import.job_id is None
    assert job_import.id


def test_job_import_can_link_existing_job(db: Session) -> None:
    job = _job("Example Corp", "Platform Engineer", "hash-link")
    db.add(job)
    db.commit()

    job_import = JobImport(
        job_id=job.id,
        source_type="url",
        source_url="https://example.com/jobs/1",
        extraction_status="extracted",
        review_status="confirmed",
    )
    db.add(job_import)
    db.commit()
    db.refresh(job_import)

    assert job_import.job_id == job.id
    assert job_import.job is not None
    assert job_import.job.company_name == "Example Corp"


def test_profile_job_evaluation_unique_constraint(db: Session) -> None:
    unique_constraints = inspect(engine).get_unique_constraints("profile_job_evaluations")
    assert any(set(constraint["column_names"]) == {"profile_id", "job_id"} for constraint in unique_constraints)

    profile_a = _profile("Ada Lovelace", "Ada")
    profile_b = _profile("Grace Hopper", "Grace")
    job = _job("Example Corp", "Platform Engineer", "hash-unique")
    db.add_all([profile_a, profile_b, job])
    db.commit()

    db.add(_evaluation(profile_a.id, job.id))
    db.commit()

    db.add(_evaluation(profile_a.id, job.id))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    db.add(_evaluation(profile_b.id, job.id))
    db.commit()


def test_foreign_keys_are_enforced(db: Session) -> None:
    foreign_keys = db.connection().exec_driver_sql("PRAGMA foreign_keys").scalar()
    assert foreign_keys == 1

    db.add(
        ResumeVersion(
            profile_id="missing-profile",
            version_type="original",
            file_path="data/profiles/missing/resumes/original/resume.pdf",
            structured_data={},
            version_number=1,
            is_original=True,
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_application_requires_valid_evaluation(db: Session) -> None:
    db.add(
        Application(
            evaluation_id="missing-evaluation",
            application_status="pending_approval",
            application_method="manual",
            verification_status="unverified",
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    profile = _profile("Ada Lovelace", "Ada")
    job = _job("Example Corp", "Platform Engineer", "hash-application")
    db.add_all([profile, job])
    db.commit()
    evaluation = _evaluation(profile.id, job.id)
    db.add(evaluation)
    db.commit()

    application = Application(
        evaluation_id=evaluation.id,
        application_status="pending_approval",
        application_method="manual",
        verification_status="unverified",
    )
    db.add(application)
    db.commit()
    db.refresh(application)
    assert application.evaluation_id == evaluation.id


def test_resume_version_belongs_to_profile(db: Session) -> None:
    db.add(
        ResumeVersion(
            profile_id="missing-profile",
            version_type="original",
            file_path="data/profiles/missing/resumes/original/resume.pdf",
            structured_data={"basics": {"name": "Unknown"}},
            version_number=1,
            is_original=True,
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    profile = _profile("Ada Lovelace", "Ada")
    db.add(profile)
    db.commit()

    resume = ResumeVersion(
        profile_id=profile.id,
        version_type="original",
        file_path=f"data/profiles/{profile.id}/resumes/original/resume.pdf",
        structured_data={"basics": {"name": "Ada Lovelace"}},
        version_number=1,
        is_original=True,
    )
    db.add(resume)
    db.commit()
    db.refresh(resume)

    assert resume.profile_id == profile.id
    assert resume.profile.profile_name == "Ada"
