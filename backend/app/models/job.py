"""Canonical job posting model."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, new_uuid, utcnow


class JobPosting(Base):
    __tablename__ = "job_postings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    source_job_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    canonical_url: Mapped[str | None] = mapped_column(String(2000), nullable=True, index=True)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    job_title: Mapped[str] = mapped_column(String(255), nullable=False)
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    experience_required: Mapped[str | None] = mapped_column(String(255), nullable=True)
    required_skills: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    preferred_skills: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    education: Mapped[str | None] = mapped_column(String(500), nullable=True)
    salary_range: Mapped[str | None] = mapped_column(String(255), nullable=True)
    employment_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    job_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    recruiter_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    posting_date: Mapped[str | None] = mapped_column(String(100), nullable=True)
    applicant_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    applicant_count_is_estimate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    first_discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )
    content_hash: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    imports: Mapped[list] = relationship("JobImport", back_populates="job")
    evaluations: Mapped[list] = relationship("ProfileJobEvaluation", back_populates="job")
    resume_versions: Mapped[list] = relationship("ResumeVersion", back_populates="source_job")
