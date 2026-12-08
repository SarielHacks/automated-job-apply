"""Schemas for profile-job evaluations."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict

from app.schemas.resume import ResumeRead


class EvaluationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    profile_id: str
    job_id: str
    match_score: float
    match_reason: str
    matched_skills: list[str]
    missing_skills: list[str]
    eligibility_status: str
    priority_score: float
    priority_tier: Optional[str] = None
    priority_breakdown: Optional[dict[str, Any]] = None
    evaluation_status: str
    created_at: datetime
    updated_at: datetime
    applicant_count: Optional[int] = None
    applicant_count_is_estimate: Optional[bool] = None
    job_title: Optional[str] = None
    company_name: Optional[str] = None


class TailorResumeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluation: EvaluationRead
    resume: ResumeRead
