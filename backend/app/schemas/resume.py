"""Pydantic schemas for resume versions and structured resume JSON."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class ResumeBasics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    summary: Optional[str] = None
    links: list[str] = Field(default_factory=list)


class ResumeSkillGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Optional[str] = None
    keywords: list[str] = Field(default_factory=list)


class ResumeWorkExperience(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company: Optional[str] = None
    position: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    highlights: list[str] = Field(default_factory=list)


class ResumeProject(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = None
    description: Optional[str] = None
    technologies: list[str] = Field(default_factory=list)
    highlights: list[str] = Field(default_factory=list)


class ResumeEducation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    institution: Optional[str] = None
    degree: Optional[str] = None
    field_of_study: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None


class ResumeCertification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = None
    issuer: Optional[str] = None
    date: Optional[str] = None


class StructuredResumeData(BaseModel):
    """JSON Resume-inspired schema used for storage and review."""

    model_config = ConfigDict(extra="forbid")

    basics: ResumeBasics = Field(default_factory=ResumeBasics)
    skills: list[ResumeSkillGroup] = Field(default_factory=list)
    work: list[ResumeWorkExperience] = Field(default_factory=list)
    projects: list[ResumeProject] = Field(default_factory=list)
    education: list[ResumeEducation] = Field(default_factory=list)
    certifications: list[ResumeCertification] = Field(default_factory=list)
    achievements: list[str] = Field(default_factory=list)
    parsing_warnings: list[str] = Field(default_factory=list)


class ResumeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    profile_id: str
    version_type: str
    file_path: str
    structured_data: dict[str, Any]
    ats_score: Optional[float]
    source_job_id: Optional[str]
    version_number: int
    created_at: datetime
    is_original: bool


class StructuredResumeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    structured_data: StructuredResumeData
