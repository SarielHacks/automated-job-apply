"""Candidate profile model."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, new_uuid, utcnow


class CandidateProfile(Base):
    __tablename__ = "candidate_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    profile_name: Mapped[str] = mapped_column(String(255), nullable=False)
    target_roles: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    core_skills: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    experience_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    experience_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    education: Mapped[str | None] = mapped_column(String(500), nullable=True)
    location_preferences: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    resumes: Mapped[list] = relationship("ResumeVersion", back_populates="profile")
    evaluations: Mapped[list] = relationship("ProfileJobEvaluation", back_populates="profile")
    search_config: Mapped[object | None] = relationship(
        "ProfileSearchConfig",
        back_populates="profile",
        uselist=False,
    )
    discovery_run_logs: Mapped[list] = relationship("DiscoveryRunLog", back_populates="profile")
