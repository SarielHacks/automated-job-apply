"""Settings schemas for Gemini keyring configuration."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class GeminiKeyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_key: str = Field(min_length=8, max_length=512)


class GeminiStatusRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    configured: bool
    masked_key: Optional[str] = None
    model_id: str
    keyring_service: str
