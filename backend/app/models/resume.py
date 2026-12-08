"""Resume version model."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, new_uuid, utcnow


class ResumeVersion(Base):
    __tablename__ = "resume_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    profile_id: Mapped[str] = mapped_column(ForeignKey("candidate_profiles.id"), nullable=False, index=True)
    version_type: Mapped[str] = mapped_column(String(32), nullable=False)
    file_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    structured_data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    ats_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_job_id: Mapped[str | None] = mapped_column(ForeignKey("job_postings.id"), nullable=True, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    is_original: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    profile: Mapped[object] = relationship("CandidateProfile", back_populates="resumes")
    source_job: Mapped[object | None] = relationship("JobPosting", back_populates="resume_versions")
    applications: Mapped[list] = relationship("Application", back_populates="resume_version")
