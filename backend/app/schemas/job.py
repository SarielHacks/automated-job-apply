"""Schemas for canonical job postings and confirm responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class JobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    source_job_id: Optional[str]
    canonical_url: Optional[str]
    company_name: str
    job_title: str
    location: Optional[str]
    experience_required: Optional[str]
    required_skills: list[str]
    preferred_skills: list[str]
    education: Optional[str]
    salary_range: Optional[str]
    employment_type: Optional[str]
    job_description: Optional[str]
    recruiter_email: Optional[str]
    posting_date: Optional[str]
    applicant_count: Optional[int] = None
    applicant_count_is_estimate: bool = True
    first_discovered_at: datetime
    last_updated_at: datetime
    content_hash: str
    created_at: datetime
    evaluation_count: int = 0


class JobImportConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    force_create_new: bool = False
    use_existing_job_id: Optional[str] = None
    profile_id: Optional[str] = None
