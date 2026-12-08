"""Dashboard overview metrics."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.dashboard import DashboardStats
from app.services import dashboard_service

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/stats", response_model=DashboardStats)
def get_dashboard_stats(
    profile_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> DashboardStats:
    return dashboard_service.get_dashboard_stats(db, profile_id=profile_id)
