"""Discovery sources, profile search configs, and scheduler control routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.discovery import (
    DiscoveryRunLogRead,
    DiscoverySourceCreate,
    DiscoverySourceRead,
    DiscoverySourceUpdate,
    ProfileSearchConfigRead,
    ProfileSearchConfigUpdate,
)
from app.services import discovery_service
from app.services.discovery_service import DiscoveryNotFoundError, DiscoveryServiceError
from app.services.scheduler_service import scheduler_service

router = APIRouter(tags=["discovery"])
profile_router = APIRouter(prefix="/profiles/{profile_id}", tags=["discovery"])


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, DiscoveryNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, DiscoveryServiceError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Discovery error")


@router.get("/discovery/sources", response_model=list[DiscoverySourceRead])
def list_discovery_sources(
    active_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[DiscoverySourceRead]:
    return [
        DiscoverySourceRead.model_validate(item)
        for item in discovery_service.list_sources(db, active_only=active_only)
    ]


@router.post("/discovery/sources", response_model=DiscoverySourceRead, status_code=status.HTTP_201_CREATED)
def create_discovery_source(
    payload: DiscoverySourceCreate,
    db: Session = Depends(get_db),
) -> DiscoverySourceRead:
    try:
        source = discovery_service.create_source(db, payload)
    except DiscoveryServiceError as exc:
        raise _http(exc) from exc
    return DiscoverySourceRead.model_validate(source)


@router.patch("/discovery/sources/{source_id}", response_model=DiscoverySourceRead)
def patch_discovery_source(
    source_id: str,
    payload: DiscoverySourceUpdate,
    db: Session = Depends(get_db),
) -> DiscoverySourceRead:
    try:
        source = discovery_service.update_source(db, source_id, payload)
    except (DiscoveryNotFoundError, DiscoveryServiceError) as exc:
        raise _http(exc) from exc
    return DiscoverySourceRead.model_validate(source)


@router.delete("/discovery/sources/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_discovery_source(source_id: str, db: Session = Depends(get_db)) -> None:
    try:
        discovery_service.delete_source(db, source_id)
    except DiscoveryNotFoundError as exc:
        raise _http(exc) from exc


@profile_router.get("/search-config", response_model=ProfileSearchConfigRead)
def get_search_config(profile_id: str, db: Session = Depends(get_db)) -> ProfileSearchConfigRead:
    try:
        config = discovery_service.get_or_create_search_config(db, profile_id)
    except DiscoveryNotFoundError as exc:
        raise _http(exc) from exc
    return ProfileSearchConfigRead.model_validate(config)


@profile_router.put("/search-config", response_model=ProfileSearchConfigRead)
async def put_search_config(
    profile_id: str,
    payload: ProfileSearchConfigUpdate,
    db: Session = Depends(get_db),
) -> ProfileSearchConfigRead:
    try:
        config = discovery_service.update_search_config(db, profile_id, payload)
        # Keep APScheduler interval in sync when enabled (async route → event loop).
        if config.is_enabled and not config.is_paused:
            scheduler_service.ensure_running()
            scheduler_service._upsert_job(profile_id, config.interval_minutes, paused=False)
            next_run = scheduler_service._job_next_run(profile_id)
            config = discovery_service.sync_schedule_timestamps(
                db,
                profile_id,
                next_run_at=next_run,
                clear_next=next_run is None,
            )
    except (DiscoveryNotFoundError, DiscoveryServiceError) as exc:
        raise _http(exc) from exc
    return ProfileSearchConfigRead.model_validate(config)


@profile_router.post("/scheduler/start", response_model=ProfileSearchConfigRead)
async def start_scheduler(profile_id: str, db: Session = Depends(get_db)) -> ProfileSearchConfigRead:
    try:
        config = scheduler_service.enable_profile_schedule(db, profile_id)
    except (DiscoveryNotFoundError, DiscoveryServiceError) as exc:
        raise _http(exc) from exc
    return ProfileSearchConfigRead.model_validate(config)


@profile_router.post("/scheduler/pause", response_model=ProfileSearchConfigRead)
async def pause_scheduler(profile_id: str, db: Session = Depends(get_db)) -> ProfileSearchConfigRead:
    try:
        config = scheduler_service.pause_profile_schedule(db, profile_id)
    except (DiscoveryNotFoundError, DiscoveryServiceError) as exc:
        raise _http(exc) from exc
    return ProfileSearchConfigRead.model_validate(config)


@profile_router.post("/scheduler/resume", response_model=ProfileSearchConfigRead)
async def resume_scheduler(profile_id: str, db: Session = Depends(get_db)) -> ProfileSearchConfigRead:
    try:
        config = scheduler_service.resume_profile_schedule(db, profile_id)
    except (DiscoveryNotFoundError, DiscoveryServiceError) as exc:
        raise _http(exc) from exc
    return ProfileSearchConfigRead.model_validate(config)


@profile_router.post("/scheduler/stop", response_model=ProfileSearchConfigRead)
async def stop_scheduler(profile_id: str, db: Session = Depends(get_db)) -> ProfileSearchConfigRead:
    try:
        config = scheduler_service.disable_profile_schedule(db, profile_id)
    except (DiscoveryNotFoundError, DiscoveryServiceError) as exc:
        raise _http(exc) from exc
    return ProfileSearchConfigRead.model_validate(config)


@profile_router.post("/discovery/run-now", response_model=DiscoveryRunLogRead)
async def run_discovery_now(profile_id: str, db: Session = Depends(get_db)) -> DiscoveryRunLogRead:
    try:
        log = scheduler_service.trigger_manual_run(db, profile_id)
    except (DiscoveryNotFoundError, DiscoveryServiceError) as exc:
        raise _http(exc) from exc
    return DiscoveryRunLogRead.model_validate(log)


@profile_router.get("/discovery/logs", response_model=list[DiscoveryRunLogRead])
def list_discovery_logs(
    profile_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[DiscoveryRunLogRead]:
    try:
        logs = discovery_service.list_run_logs(db, profile_id, limit=limit)
    except DiscoveryNotFoundError as exc:
        raise _http(exc) from exc
    return [DiscoveryRunLogRead.model_validate(item) for item in logs]
