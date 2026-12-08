"""Pydantic schemas for explainable ATS scoring responses."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.resume import ResumeRead


class AtsCategoryBreakdown(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str
    score: float = Field(ge=0)
    max_score: float = Field(gt=0)
    findings: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)


class AtsScoreResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resume_id: str
    profile_id: str
    ats_score: float = Field(ge=0, le=100)
    target_score: float = 80.0
    meets_target: bool
    categories: list[AtsCategoryBreakdown]
    disclaimer: str
    resume: ResumeRead


class OptimizeResumeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_resume_id: str
    optimized_resume: ResumeRead
    ats_score: Optional[float] = None
    changes_summary: list[str] = Field(default_factory=list)
    disclaimer: str
