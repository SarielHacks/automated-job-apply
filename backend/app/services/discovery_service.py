"""CRUD for discovery sources, profile search configs, and run logs."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.discovery import DiscoveryRunLog, DiscoverySource, ProfileSearchConfig
from app.models.profile import CandidateProfile
from app.schemas.discovery import (
    DiscoverySourceCreate,
    DiscoverySourceUpdate,
    ProfileSearchConfigUpdate,
)

ALLOWED_SOURCE_TYPES = {
    "greenhouse_board",
    "lever_board",
    "ashby_board",
    "portal_feed",
    "gmail_alerts",
}
MIN_INTERVAL_MINUTES = 15
DEFAULT_INTERVAL_MINUTES = 60
DEFAULT_MIN_MATCH_SCORE = 50.0
DEFAULT_WORK_MODES = ["remote", "hybrid", "onsite"]


class DiscoveryNotFoundError(LookupError):
    pass


class DiscoveryServiceError(ValueError):
    pass


def _require_profile(db: Session, profile_id: str) -> CandidateProfile:
    profile = db.get(CandidateProfile, profile_id)
    if profile is None:
        raise DiscoveryNotFoundError(f"Profile {profile_id} not found.")
    return profile


def create_source(db: Session, payload: DiscoverySourceCreate) -> DiscoverySource:
    if payload.source_type not in ALLOWED_SOURCE_TYPES:
        raise DiscoveryServiceError(f"Unsupported source_type: {payload.source_type}")
    source = DiscoverySource(
        source_type=payload.source_type,
        name=payload.name.strip(),
        identifier=payload.identifier.strip(),
        config_json=payload.config_json,
        is_active=payload.is_active,
    )
    db.add(source)
    db.commit()
    db.refresh(source)
    return source


def list_sources(db: Session, *, active_only: bool = False) -> list[DiscoverySource]:
    stmt = select(DiscoverySource).order_by(DiscoverySource.created_at.desc())
    if active_only:
        stmt = stmt.where(DiscoverySource.is_active.is_(True))
    return list(db.scalars(stmt).all())


def get_source(db: Session, source_id: str) -> DiscoverySource:
    source = db.get(DiscoverySource, source_id)
    if source is None:
        raise DiscoveryNotFoundError(f"Discovery source {source_id} not found.")
    return source


def update_source(db: Session, source_id: str, payload: DiscoverySourceUpdate) -> DiscoverySource:
    source = get_source(db, source_id)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is not None:
        data["name"] = data["name"].strip()
    if "identifier" in data and data["identifier"] is not None:
        data["identifier"] = data["identifier"].strip()
    for key, value in data.items():
        setattr(source, key, value)
    db.add(source)
    db.commit()
    db.refresh(source)
    return source


def delete_source(db: Session, source_id: str) -> None:
    source = get_source(db, source_id)
    db.delete(source)
    db.commit()


def get_or_create_search_config(db: Session, profile_id: str) -> ProfileSearchConfig:
    _require_profile(db, profile_id)
    existing = db.scalar(
        select(ProfileSearchConfig).where(ProfileSearchConfig.profile_id == profile_id)
    )
    if existing is not None:
        return existing

    profile = db.get(CandidateProfile, profile_id)
    assert profile is not None
    config = ProfileSearchConfig(
        profile_id=profile_id,
        keywords=list(profile.target_roles or []),
        locations=list(profile.location_preferences or []),
        work_modes=list(DEFAULT_WORK_MODES),
        min_match_score=DEFAULT_MIN_MATCH_SCORE,
        interval_minutes=DEFAULT_INTERVAL_MINUTES,
        is_enabled=False,
        is_paused=False,
    )
    db.add(config)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        existing = db.scalar(
            select(ProfileSearchConfig).where(ProfileSearchConfig.profile_id == profile_id)
        )
        if existing is not None:
            return existing
        raise DiscoveryServiceError("Could not create profile search config.") from exc
    db.refresh(config)
    return config


def update_search_config(
    db: Session,
    profile_id: str,
    payload: ProfileSearchConfigUpdate,
) -> ProfileSearchConfig:
    config = get_or_create_search_config(db, profile_id)
    data = payload.model_dump(exclude_unset=True)
    if "interval_minutes" in data and data["interval_minutes"] is not None:
        if int(data["interval_minutes"]) < MIN_INTERVAL_MINUTES:
            raise DiscoveryServiceError(f"interval_minutes must be >= {MIN_INTERVAL_MINUTES}.")
    if "keywords" in data and data["keywords"] is not None:
        data["keywords"] = [str(item).strip() for item in data["keywords"] if str(item).strip()]
    if "locations" in data and data["locations"] is not None:
        data["locations"] = [str(item).strip() for item in data["locations"] if str(item).strip()]
    for key, value in data.items():
        setattr(config, key, value)
    db.add(config)
    db.commit()
    db.refresh(config)
    return config


def list_run_logs(db: Session, profile_id: str, *, limit: int = 50) -> list[DiscoveryRunLog]:
    _require_profile(db, profile_id)
    stmt = (
        select(DiscoveryRunLog)
        .where(DiscoveryRunLog.profile_id == profile_id)
        .order_by(DiscoveryRunLog.started_at.desc())
        .limit(max(1, min(limit, 200)))
    )
    return list(db.scalars(stmt).all())


def create_run_log(
    db: Session,
    *,
    profile_id: str,
    trigger_type: str,
    status: str = "running",
    source_id: str | None = None,
    jobs_fetched: int = 0,
    jobs_new: int = 0,
    jobs_duplicate: int = 0,
    error_message: str | None = None,
) -> DiscoveryRunLog:
    _require_profile(db, profile_id)
    if source_id is not None:
        get_source(db, source_id)
    log = DiscoveryRunLog(
        profile_id=profile_id,
        source_id=source_id,
        trigger_type=trigger_type,
        status=status,
        jobs_fetched=jobs_fetched,
        jobs_new=jobs_new,
        jobs_duplicate=jobs_duplicate,
        error_message=error_message,
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return log


def complete_run_log(
    db: Session,
    log_id: str,
    *,
    status: str,
    jobs_fetched: int = 0,
    jobs_new: int = 0,
    jobs_duplicate: int = 0,
    error_message: str | None = None,
) -> DiscoveryRunLog:
    from app.models.base import utcnow

    log = db.get(DiscoveryRunLog, log_id)
    if log is None:
        raise DiscoveryNotFoundError(f"Discovery run log {log_id} not found.")
    log.status = status
    log.jobs_fetched = jobs_fetched
    log.jobs_new = jobs_new
    log.jobs_duplicate = jobs_duplicate
    log.error_message = error_message
    log.finished_at = utcnow()
    db.add(log)
    db.commit()
    db.refresh(log)
    return log


def run_discovery_stub(
    db: Session,
    profile_id: str,
    *,
    trigger_type: str = "manual",
) -> DiscoveryRunLog:
    """Milestone 2A placeholder: record a completed DiscoveryRunLog without crawling.

    Milestones 2B+ will replace this with the real ATS/portal/Gmail orchestrator.
    """
    get_or_create_search_config(db, profile_id)
    log = create_run_log(db, profile_id=profile_id, trigger_type=trigger_type, status="running")
    return complete_run_log(
        db,
        log.id,
        status="completed",
        jobs_fetched=0,
        jobs_new=0,
        jobs_duplicate=0,
        error_message=None,
    )


def sync_schedule_timestamps(
    db: Session,
    profile_id: str,
    *,
    last_run_at: Any | None = None,
    next_run_at: Any | None = None,
    clear_next: bool = False,
) -> ProfileSearchConfig:
    config = get_or_create_search_config(db, profile_id)
    if last_run_at is not None:
        config.last_run_at = last_run_at
    if clear_next:
        config.next_run_at = None
    elif next_run_at is not None:
        config.next_run_at = next_run_at
    db.add(config)
    db.commit()
    db.refresh(config)
    return config
