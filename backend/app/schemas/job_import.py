"""Pydantic schemas for manual job import foundation (Milestone 1D)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


ImportSourceType = Literal["image", "url", "text"]


class JobImportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_type: ImportSourceType


class JobImportTextAttach(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=200_000)

    @field_validator("text")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Pasted text cannot be empty.")
        return cleaned


class JobImportUrlAttach(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=8, max_length=2000)

    @field_validator("url")
    @classmethod
    def validate_http_url(cls, value: str) -> str:
        cleaned = value.strip()
        lowered = cleaned.lower()
        if not (lowered.startswith("http://") or lowered.startswith("https://")):
            raise ValueError("Only http and https URLs are accepted.")
        # Reject obvious non-network schemes that might sneak past startswith tricks.
        if any(token in lowered.split(":", 1)[0] for token in ("javascript", "file", "data")):
            raise ValueError("Only http and https URLs are accepted.")
        # Light structural check via HttpUrl without fetching.
        HttpUrl(cleaned)
        return cleaned


class ImportArtifactRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int
    short_id: str
    kind: str
    content_type: str
    original_filename: str
    original_relpath: str
    processed_filename: str
    processed_relpath: str
    original_bytes: int
    processed_bytes: int
    source_hint: Optional[str] = None


class JobImportReviewUpdate(BaseModel):
    """User corrections saved during extraction review (Milestone 1E)."""

    model_config = ConfigDict(extra="forbid")

    job_title: Optional[str] = None
    company_name: Optional[str] = None
    location: Optional[str] = None
    experience_required: Optional[str] = None
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    education: Optional[str] = None
    salary_range: Optional[str] = None
    employment_type: Optional[str] = None
    job_description: Optional[str] = None
    recruiter_email: Optional[str] = None
    application_url: Optional[str] = None
    posting_date: Optional[str] = None
    selected_profile_id: Optional[str] = None


class JobImportRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    job_id: Optional[str]
    source_type: str
    source_url: Optional[str]
    original_files_path: Optional[str]
    extraction_result: Optional[dict[str, Any]]
    extraction_status: str
    review_status: str
    profile_recommendation: Optional[dict[str, Any]]
    created_at: datetime
    confirmed_at: Optional[datetime]
    source_text: Optional[str] = None
    artifacts: list[ImportArtifactRead] = Field(default_factory=list)
    image_count: int = 0
    processed_total_bytes: int = 0
    user_corrections: Optional[dict[str, Any]] = None
    extraction_error: Optional[str] = None

