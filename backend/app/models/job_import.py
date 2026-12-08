"""Job import model. job_id stays null until the user confirms the import."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, new_uuid, utcnow


class JobImport(Base):
    __tablename__ = "job_imports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    job_id: Mapped[Optional[str]] = mapped_column(ForeignKey("job_postings.id"), nullable=True, index=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    original_files_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    extraction_result: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    extraction_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unreviewed")
    profile_recommendation: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    job: Mapped[Optional[object]] = relationship("JobPosting", back_populates="imports")
