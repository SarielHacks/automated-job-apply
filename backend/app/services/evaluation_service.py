"""Profile-job evaluation scoring and retrieval."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.evaluation import ProfileJobEvaluation
from app.models.job import JobPosting
from app.models.profile import CandidateProfile
from app.models.resume import ResumeVersion
from app.services.duplicate_service import find_profile_duplicate_state


class EvaluationNotFoundError(LookupError):
    pass


class EvaluationServiceError(ValueError):
    pass


def _norm(value: str) -> str:
    return "".join(ch for ch in value.lower() if ch.isalnum() or ch in "+.#")


def _profile_skill_set(profile: CandidateProfile, db: Session) -> set[str]:
    skills = {str(item).strip() for item in (profile.core_skills or []) if str(item).strip()}
    # Prefer latest original/optimized resume structured skills when present.
    resumes = list(
        db.scalars(
            select(ResumeVersion)
            .where(ResumeVersion.profile_id == profile.id)
            .order_by(ResumeVersion.version_number.desc())
        ).all()
    )
    for resume in resumes:
        data = resume.structured_data or {}
        for group in data.get("skills") or []:
            if isinstance(group, dict):
                for keyword in group.get("keywords") or []:
                    if keyword:
                        skills.add(str(keyword).strip())
        break
    return {s for s in skills if s}


def score_profile_against_job(
    db: Session,
    profile: CandidateProfile,
    job: JobPosting,
) -> dict[str, Any]:
    profile_skills = _profile_skill_set(profile, db)
    required = [str(s).strip() for s in (job.required_skills or []) if str(s).strip()]
    preferred = [str(s).strip() for s in (job.preferred_skills or []) if str(s).strip()]

    normalized_profile = {_norm(s): s for s in profile_skills}
    matched: list[str] = []
    missing: list[str] = []
    for skill in required:
        key = _norm(skill)
        if key and key in normalized_profile:
            matched.append(normalized_profile[key])
        else:
            missing.append(skill)

    preferred_hits = 0
    for skill in preferred:
        if _norm(skill) in normalized_profile:
            preferred_hits += 1

    required_ratio = (len(matched) / len(required)) if required else 0.6
    preferred_ratio = (preferred_hits / len(preferred)) if preferred else 0.0

    role_bonus = 0.0
    title = (job.job_title or "").lower()
    for role in profile.target_roles or []:
        if role and str(role).lower() in title:
            role_bonus = 10.0
            break

    match_score = round(min(100.0, required_ratio * 70.0 + preferred_ratio * 20.0 + role_bonus), 2)
    if match_score >= 75 and not missing:
        eligibility = "eligible"
    elif match_score >= 55:
        eligibility = "partial"
    else:
        eligibility = "stretch"

    priority = round(min(100.0, match_score + (5.0 if job.location and "remote" in job.location.lower() else 0.0)), 2)
    reason_parts = [
        f"Matched {len(matched)}/{len(required) or 0} required skills",
        f"{preferred_hits}/{len(preferred) or 0} preferred skills",
    ]
    if role_bonus:
        reason_parts.append("target role overlap with job title")
    return {
        "match_score": match_score,
        "match_reason": "; ".join(reason_parts),
        "matched_skills": matched,
        "missing_skills": missing,
        "eligibility_status": eligibility,
        "priority_score": priority,
        "evaluation_status": "completed",
    }


def get_evaluation(db: Session, evaluation_id: str) -> ProfileJobEvaluation:
    evaluation = db.get(ProfileJobEvaluation, evaluation_id)
    if evaluation is None:
        raise EvaluationNotFoundError(f"Evaluation '{evaluation_id}' was not found.")
    return evaluation


def list_job_evaluations(db: Session, job_id: str) -> list[ProfileJobEvaluation]:
    return list(
        db.scalars(
            select(ProfileJobEvaluation)
            .where(ProfileJobEvaluation.job_id == job_id)
            .order_by(ProfileJobEvaluation.created_at.desc())
        ).all()
    )


def list_profile_evaluations(db: Session, profile_id: str) -> list[ProfileJobEvaluation]:
    return list(
        db.scalars(
            select(ProfileJobEvaluation)
            .where(ProfileJobEvaluation.profile_id == profile_id)
            .order_by(ProfileJobEvaluation.created_at.desc())
        ).all()
    )


def create_or_get_evaluation(
    db: Session,
    *,
    profile_id: str,
    job_id: str,
) -> tuple[ProfileJobEvaluation, bool]:
    """
    Create a ProfileJobEvaluation or return the existing one.

    Returns (evaluation, created).
    """
    profile = db.get(CandidateProfile, profile_id)
    if profile is None or not profile.is_active:
        raise EvaluationServiceError("profile_id must reference an active candidate profile.")
    job = db.get(JobPosting, job_id)
    if job is None:
        raise EvaluationServiceError(f"Job '{job_id}' was not found.")

    existing_state = find_profile_duplicate_state(db, profile_id=profile_id, job_id=job_id)
    if existing_state.evaluation is not None:
        return existing_state.evaluation, False

    scored = score_profile_against_job(db, profile, job)
    evaluation = ProfileJobEvaluation(
        profile_id=profile_id,
        job_id=job_id,
        match_score=scored["match_score"],
        match_reason=scored["match_reason"],
        matched_skills=scored["matched_skills"],
        missing_skills=scored["missing_skills"],
        eligibility_status=scored["eligibility_status"],
        priority_score=scored["priority_score"],
        evaluation_status=scored["evaluation_status"],
    )
    db.add(evaluation)
    db.commit()
    db.refresh(evaluation)
    return evaluation, True
