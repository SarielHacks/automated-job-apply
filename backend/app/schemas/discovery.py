"""Pydantic schemas for discovery sources, search configs, and run logs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

SOURCE_TYPES = Literal[
    "greenhouse_board",
    "lever_board",
    "ashby_board",
    "portal_feed",
    "gmail_alerts",
]


class DiscoverySourceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_type: SOURCE_TYPES
    name: str = Field(min_length=1, max_length=255)
    identifier: str = Field(min_length=1, max_length=2000)
    config_json: Optional[dict[str, Any]] = None
    is_active: bool = True


class DiscoverySourceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    identifier: Optional[str] = Field(default=None, min_length=1, max_length=2000)
    config_json: Optional[dict[str, Any]] = None
    is_active: Optional[bool] = None


class DiscoverySourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    source_type: str
    name: str
    identifier: str
    config_json: Optional[dict[str, Any]] = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ProfileSearchConfigUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    keywords: Optional[list[str]] = None
    locations: Optional[list[str]] = None
    work_modes: Optional[list[str]] = None
    min_match_score: Optional[float] = Field(default=None, ge=0, le=100)
    interval_minutes: Optional[int] = Field(default=None, ge=15)

    @field_validator("work_modes")
    @classmethod
    def validate_work_modes(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return value
        allowed = {"remote", "hybrid", "onsite"}
        cleaned = [item.strip().lower() for item in value if item and str(item).strip()]
        invalid = [item for item in cleaned if item not in allowed]
        if invalid:
            raise ValueError(f"Unsupported work modes: {', '.join(invalid)}")
        return cleaned


class ProfileSearchConfigRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    profile_id: str
    keywords: list[str]
    locations: list[str]
    work_modes: list[str]
    min_match_score: float
    interval_minutes: int
    is_enabled: bool
    is_paused: bool
    last_run_at: Optional[datetime] = None
    next_run_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class DiscoveryRunLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    profile_id: str
    source_id: Optional[str] = None
    trigger_type: str
    status: str
    jobs_fetched: int
    jobs_new: int
    jobs_duplicate: int
    error_message: Optional[str] = None
    started_at: datetime
    finished_at: Optional[datetime] = None
