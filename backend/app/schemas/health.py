"""Health check response models."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str


class DatabaseHealthResponse(BaseModel):
    status: str
    foreign_keys: int
    journal_mode: str
