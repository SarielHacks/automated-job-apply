"""Shared ATS connector types and registry helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Protocol

from pydantic import BaseModel, ConfigDict, Field


@dataclass
class ConnectorJobPayload:
    source_type: str
    source_job_id: Optional[str] = None
    canonical_url: Optional[str] = None
    company_name: Optional[str] = None
    job_title: Optional[str] = None
    location: Optional[str] = None
    experience_required: Optional[str] = None
    required_skills: list[str] = field(default_factory=list)
    preferred_skills: list[str] = field(default_factory=list)
    education: Optional[str] = None
    salary_range: Optional[str] = None
    employment_type: Optional[str] = None
    job_description: Optional[str] = None
    recruiter_email: Optional[str] = None
    application_url: Optional[str] = None
    posting_date: Optional[str] = None
    raw: dict[str, Any] = field(default_factory=dict)

    def to_extraction_dict(self) -> dict[str, Any]:
        """Return JobExtraction-compatible fields only (extras stored separately)."""
        return {
            "job_title": self.job_title,
            "company_name": self.company_name,
            "location": self.location,
            "experience_required": self.experience_required,
            "required_skills": list(self.required_skills),
            "preferred_skills": list(self.preferred_skills),
            "education": self.education,
            "salary_range": self.salary_range,
            "employment_type": self.employment_type,
            "job_description": self.job_description,
            "recruiter_email": self.recruiter_email,
            "application_url": self.application_url or self.canonical_url,
            "posting_date": self.posting_date,
            "extraction_confidence": 0.95,
            "conflicts_detected": [],
            "fields_requiring_review": [
                name
                for name, value in {
                    "job_title": self.job_title,
                    "company_name": self.company_name,
                    "location": self.location,
                    "job_description": self.job_description,
                }.items()
                if not value
            ],
            "field_evidence": [
                {"field_name": "source", "source_quote": f"Tier-1 {self.source_type} connector"}
            ],
            "profile_match": None,
        }


class DiscoveredJob(BaseModel):
    """Normalized board/portal listing used by the Milestone 2B discovery orchestrator."""

    model_config = ConfigDict(extra="forbid")

    source_job_id: Optional[str] = None
    canonical_url: Optional[str] = None
    company_name: str = Field(min_length=1)
    job_title: str = Field(min_length=1)
    location: Optional[str] = None
    work_mode: Optional[str] = None  # remote | hybrid | onsite | None
    experience_required: Optional[str] = None
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    job_description: Optional[str] = None
    posting_date: Optional[str] = None
    applicant_count: Optional[int] = None
    employment_type: Optional[str] = None
    raw_payload: dict[str, Any] = Field(default_factory=dict)

    def to_job_create_kwargs(self) -> dict[str, Any]:
        return {
            "company_name": self.company_name,
            "job_title": self.job_title,
            "location": self.location,
            "experience_required": self.experience_required,
            "required_skills": list(self.required_skills),
            "preferred_skills": list(self.preferred_skills),
            "employment_type": self.employment_type,
            "job_description": self.job_description,
            "posting_date": self.posting_date,
            "canonical_url": self.canonical_url,
            "source_job_id": self.source_job_id,
            "applicant_count": self.applicant_count,
            # Portal/ATS/Gmail-sourced counts are approximate (Business Rule 7).
            "applicant_count_is_estimate": True if self.applicant_count is not None else True,
        }


class AtsConnector(Protocol):
    name: str

    def matches(self, url: str) -> bool: ...

    def fetch(self, url: str) -> ConnectorJobPayload: ...


def strip_html(value: str | None) -> str | None:
    if not value:
        return value
    import re

    cleaned = re.sub(r"<[^>]+>", " ", str(value))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or None


def infer_work_mode(*parts: str | None) -> str | None:
    blob = " ".join(part for part in parts if part).lower()
    if not blob:
        return None
    if "remote" in blob or "work from home" in blob or "wfh" in blob:
        return "remote"
    if "hybrid" in blob:
        return "hybrid"
    if "onsite" in blob or "on-site" in blob or "in office" in blob or "office" in blob:
        return "onsite"
    return None
