"""Application and database health routes."""

from fastapi import APIRouter, HTTPException

from app.database import database_health
from app.schemas.health import DatabaseHealthResponse, HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/health/database", response_model=DatabaseHealthResponse)
def health_database() -> DatabaseHealthResponse:
    try:
        payload = database_health()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    if payload["foreign_keys"] != 1 or payload["journal_mode"] != "wal":
        raise HTTPException(status_code=503, detail="Database pragmas are not configured")
    return DatabaseHealthResponse(**payload)
