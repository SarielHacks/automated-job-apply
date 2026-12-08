"""Gemini Structured Output schemas for job extraction (Milestone 1E)."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class FieldEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field_name: str
    source_quote: str


class ProfileMatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recommended_profile_id: Optional[str] = None
    match_score: float = Field(ge=0, le=100)
    match_reason: str


class JobExtraction(BaseModel):
    """Structured Gemini response — no free-form dict[str, str] fields."""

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

    extraction_confidence: float = Field(ge=0, le=1)
    conflicts_detected: list[str] = Field(default_factory=list)
    fields_requiring_review: list[str] = Field(default_factory=list)
    field_evidence: list[FieldEvidence] = Field(default_factory=list)

    profile_match: Optional[ProfileMatch] = None
