"""Shared ATS connector types and registry helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Protocol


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


class AtsConnector(Protocol):
    name: str

    def matches(self, url: str) -> bool: ...

    def fetch(self, url: str) -> ConnectorJobPayload: ...
