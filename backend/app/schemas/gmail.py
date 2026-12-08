"""Schemas for per-profile Gmail OAuth status and connect flow."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class GmailConnectResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authorization_url: str
    redirect_uri: str
    scopes: list[str]
    state: str


class GmailStatusRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connected: bool
    email: Optional[str] = None
    scopes: list[str] = Field(default_factory=list)
    expiry: Optional[str] = None
    keyring_service: str


class GmailOAuthClientUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: str = Field(min_length=8)
    client_secret: str = Field(min_length=8)
