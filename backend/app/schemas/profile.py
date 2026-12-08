"""Pydantic schemas for candidate profiles."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ProfileCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    profile_name: str = Field(min_length=1, max_length=255)
    target_roles: list[str] = Field(default_factory=list)
    core_skills: list[str] = Field(default_factory=list)
    experience_min: Optional[int] = Field(default=None, ge=0)
    experience_max: Optional[int] = Field(default=None, ge=0)
    education: Optional[str] = Field(default=None, max_length=500)
    location_preferences: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def experience_range_is_ordered(self) -> "ProfileCreate":
        if (
            self.experience_min is not None
            and self.experience_max is not None
            and self.experience_max < self.experience_min
        ):
            raise ValueError("experience_max must be greater than or equal to experience_min")
        return self


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    profile_name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    target_roles: Optional[list[str]] = None
    core_skills: Optional[list[str]] = None
    experience_min: Optional[int] = Field(default=None, ge=0)
    experience_max: Optional[int] = Field(default=None, ge=0)
    education: Optional[str] = Field(default=None, max_length=500)
    location_preferences: Optional[list[str]] = None
    is_active: Optional[bool] = None


class ProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    profile_name: str
    target_roles: list[str]
    core_skills: list[str]
    experience_min: Optional[int]
    experience_max: Optional[int]
    education: Optional[str]
    location_preferences: list[str]
    created_at: datetime
    updated_at: datetime
    is_active: bool
