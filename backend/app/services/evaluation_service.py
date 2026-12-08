"""Profile-job evaluation scoring and retrieval."""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.base import utcnow
from app.models.evaluation import ProfileJobEvaluation
from app.models.job import JobPosting
from app.models.profile import CandidateProfile
from app.models.resume import ResumeVersion
from app.services.duplicate_service import find_profile_duplicate_state
from app.services.priority_service import PRIORITY_TIERS, calculate_job_priority, experience_fit_score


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

    exp_score, experience_fit, _exp_label = experience_fit_score(job, profile)
    priority = calculate_job_priority(
        job,
        profile,
        match_score=match_score,
        experience_fit=experience_fit,
    )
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
        "experience_fit": experience_fit,
        "experience_score": exp_score,
        "priority_score": priority.priority_score,
        "priority_tier": priority.priority_tier,
        "priority_breakdown": priority.priority_breakdown,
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
            .order_by(ProfileJobEvaluation.priority_score.desc(), ProfileJobEvaluation.created_at.desc())
        ).all()
    )


def list_profile_evaluations(
    db: Session,
    profile_id: str,
    *,
    priority_tier: str | None = None,
) -> list[ProfileJobEvaluation]:
    stmt = select(ProfileJobEvaluation).where(ProfileJobEvaluation.profile_id == profile_id)
    if priority_tier:
        tier = priority_tier.strip().lower()
        if tier not in PRIORITY_TIERS:
            raise EvaluationServiceError(
                f"priority_tier must be one of: {', '.join(PRIORITY_TIERS)}"
            )
        stmt = stmt.where(ProfileJobEvaluation.priority_tier == tier)
    stmt = stmt.order_by(
        ProfileJobEvaluation.priority_score.desc(),
        ProfileJobEvaluation.created_at.desc(),
    )
    return list(db.scalars(stmt).all())


def _apply_scored_fields(evaluation: ProfileJobEvaluation, scored: dict[str, Any]) -> None:
    evaluation.match_score = scored["match_score"]
    evaluation.match_reason = scored["match_reason"]
    evaluation.matched_skills = scored["matched_skills"]
    evaluation.missing_skills = scored["missing_skills"]
    evaluation.eligibility_status = scored["eligibility_status"]
    evaluation.priority_score = scored["priority_score"]
    evaluation.priority_tier = scored["priority_tier"]
    evaluation.priority_breakdown = scored["priority_breakdown"]
    evaluation.evaluation_status = scored["evaluation_status"]
    evaluation.updated_at = utcnow()


def create_or_get_evaluation(
    db: Session,
    *,
    profile_id: str,
    job_id: str,
    refresh: bool = False,
) -> tuple[ProfileJobEvaluation, bool]:
    """
    Create a ProfileJobEvaluation or return the existing one.

    When refresh=True and an evaluation already exists, re-score match + priority.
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
        evaluation = existing_state.evaluation
        if refresh:
            scored = score_profile_against_job(db, profile, job)
            _apply_scored_fields(evaluation, scored)
            db.add(evaluation)
            db.commit()
            db.refresh(evaluation)
        return evaluation, False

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
        priority_tier=scored["priority_tier"],
        priority_breakdown=scored["priority_breakdown"],
        evaluation_status=scored["evaluation_status"],
    )
    db.add(evaluation)
    db.commit()
    db.refresh(evaluation)
    return evaluation, True


def evaluate_job_for_profile(
    db: Session,
    *,
    profile_id: str,
    job_id: str,
) -> tuple[ProfileJobEvaluation, bool]:
    """Create or re-evaluate a job for a profile (always refreshes scores)."""
    return create_or_get_evaluation(db, profile_id=profile_id, job_id=job_id, refresh=True)


def recalculate_priorities_for_profile(db: Session, profile_id: str) -> list[ProfileJobEvaluation]:
    """Refresh freshness/competition/location priority fields on active evaluations."""
    profile = db.get(CandidateProfile, profile_id)
    if profile is None or not profile.is_active:
        raise EvaluationServiceError("profile_id must reference an active candidate profile.")

    evaluations = list(
        db.scalars(
            select(ProfileJobEvaluation).where(ProfileJobEvaluation.profile_id == profile_id)
        ).all()
    )
    updated: list[ProfileJobEvaluation] = []
    for evaluation in evaluations:
        job = db.get(JobPosting, evaluation.job_id)
        if job is None:
            continue
        _, experience_fit, _ = experience_fit_score(job, profile)
        priority = calculate_job_priority(
            job,
            profile,
            match_score=evaluation.match_score,
            experience_fit=experience_fit,
        )
        evaluation.priority_score = priority.priority_score
        evaluation.priority_tier = priority.priority_tier
        evaluation.priority_breakdown = priority.priority_breakdown
        evaluation.updated_at = utcnow()
        db.add(evaluation)
        updated.append(evaluation)
    db.commit()
    for evaluation in updated:
        db.refresh(evaluation)
    return list_profile_evaluations(db, profile_id)
