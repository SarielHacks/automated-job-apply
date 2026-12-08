"""Profile-specific evaluation of a canonical job."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, new_uuid, utcnow


class ProfileJobEvaluation(Base):
    __tablename__ = "profile_job_evaluations"
    __table_args__ = (
        UniqueConstraint("profile_id", "job_id", name="uq_profile_job_evaluations_profile_id_job_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    profile_id: Mapped[str] = mapped_column(ForeignKey("candidate_profiles.id"), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("job_postings.id"), nullable=False, index=True)
    match_score: Mapped[float] = mapped_column(Float, nullable=False)
    match_reason: Mapped[str] = mapped_column(Text, nullable=False)
    matched_skills: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    missing_skills: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    eligibility_status: Mapped[str] = mapped_column(String(64), nullable=False)
    priority_score: Mapped[float] = mapped_column(Float, nullable=False)
    priority_tier: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    priority_breakdown: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    evaluation_status: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )

    profile: Mapped[object] = relationship("CandidateProfile", back_populates="evaluations")
    job: Mapped[object] = relationship("JobPosting", back_populates="evaluations")
    applications: Mapped[list] = relationship("Application", back_populates="evaluation")
