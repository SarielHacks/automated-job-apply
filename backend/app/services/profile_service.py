"""Candidate profile persistence. HTTP concerns stay in the route layer."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.base import utcnow
from app.models.profile import CandidateProfile
from app.schemas.profile import ProfileCreate, ProfileUpdate


class ProfileValidationError(ValueError):
    """Raised when a profile change violates a domain rule."""


def _validate_experience(experience_min: int | None, experience_max: int | None) -> None:
    if experience_min is not None and experience_max is not None and experience_max < experience_min:
        raise ProfileValidationError("experience_max must be greater than or equal to experience_min")


def create_profile(db: Session, data: ProfileCreate) -> CandidateProfile:
    _validate_experience(data.experience_min, data.experience_max)
    profile = CandidateProfile(**data.model_dump())
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def list_active_profiles(db: Session) -> list[CandidateProfile]:
    statement = (
        select(CandidateProfile)
        .where(CandidateProfile.is_active.is_(True))
        .order_by(CandidateProfile.created_at.asc(), CandidateProfile.id.asc())
    )
    return list(db.scalars(statement).all())


def get_profile(db: Session, profile_id: str) -> CandidateProfile | None:
    return db.get(CandidateProfile, profile_id)


def update_profile(db: Session, profile_id: str, data: ProfileUpdate) -> CandidateProfile | None:
    profile = get_profile(db, profile_id)
    if profile is None:
        return None

    updates = data.model_dump(exclude_unset=True)
    experience_min = updates.get("experience_min", profile.experience_min)
    experience_max = updates.get("experience_max", profile.experience_max)
    _validate_experience(experience_min, experience_max)

    for field, value in updates.items():
        setattr(profile, field, value)
    profile.updated_at = utcnow()
    db.commit()
    db.refresh(profile)
    return profile


def archive_profile(db: Session, profile_id: str) -> CandidateProfile | None:
    profile = get_profile(db, profile_id)
    if profile is None:
        return None
    profile.is_active = False
    profile.updated_at = utcnow()
    db.commit()
    db.refresh(profile)
    return profile
