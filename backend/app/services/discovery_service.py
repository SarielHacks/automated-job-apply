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


def _normalize_token(value: str) -> str:
    return "".join(ch for ch in value.lower() if ch.isalnum() or ch.isspace()).strip()


def resolve_search_filters(
    profile: CandidateProfile,
    config: ProfileSearchConfig,
) -> dict[str, Any]:
    """Keywords/locations fall back to profile target_roles / location_preferences."""
    keywords = [str(k).strip() for k in (config.keywords or []) if str(k).strip()]
    if not keywords:
        keywords = [str(k).strip() for k in (profile.target_roles or []) if str(k).strip()]
    locations = [str(k).strip() for k in (config.locations or []) if str(k).strip()]
    if not locations:
        locations = [str(k).strip() for k in (profile.location_preferences or []) if str(k).strip()]
    work_modes = [str(k).strip().lower() for k in (config.work_modes or []) if str(k).strip()]
    return {
        "keywords": keywords,
        "locations": locations,
        "work_modes": work_modes,
        "min_match_score": float(config.min_match_score or DEFAULT_MIN_MATCH_SCORE),
    }


def job_matches_filters(
    job: Any,
    *,
    keywords: list[str],
    locations: list[str],
    work_modes: list[str],
) -> bool:
    """Deterministic keyword / location / work-mode gate before persist/evaluate."""
    from app.connectors.base import DiscoveredJob

    if not isinstance(job, DiscoveredJob):
        return False

    haystack = " ".join(
        part
        for part in (
            job.job_title,
            job.company_name,
            job.location,
            job.job_description,
            " ".join(job.required_skills or []),
            " ".join(job.preferred_skills or []),
        )
        if part
    ).lower()

    if keywords:
        keyword_hit = False
        for keyword in keywords:
            needle = keyword.lower().strip()
            if not needle:
                continue
            if needle in haystack or _normalize_token(needle) in _normalize_token(haystack):
                keyword_hit = True
                break
        if not keyword_hit:
            return False

    if locations:
        loc = (job.location or "").lower()
        desc = (job.job_description or "").lower()
        location_hit = any(
            location.lower() in loc or location.lower() in desc for location in locations
        )
        remote_hit = any(location.lower() == "remote" for location in locations) and (
            (job.work_mode or "").lower() == "remote"
        )
        if not (location_hit or remote_hit):
            return False

    if work_modes:
        mode = (job.work_mode or "").lower()
        if mode and mode not in {m.lower() for m in work_modes}:
            return False
    return True


def fetch_jobs_for_source(
    source: DiscoverySource,
    *,
    db: Session | None = None,
    profile_id: str | None = None,
) -> list[Any]:
    """Dispatch to board/portal/Gmail connectors (HTTP via SSRF-safe helpers)."""
    from app.connectors.ashby import list_ashby_board_jobs
    from app.connectors.gmail_alerts import list_gmail_alert_jobs
    from app.connectors.greenhouse import list_greenhouse_board_jobs
    from app.connectors.lever import list_lever_board_jobs
    from app.connectors.portal_feed import list_portal_feed_jobs

    identifier = (source.identifier or "").strip()
    if source.source_type != "gmail_alerts" and not identifier:
        raise DiscoveryServiceError(f"Discovery source '{source.name}' has an empty identifier.")

    if source.source_type == "greenhouse_board":
        return list_greenhouse_board_jobs(identifier)
    if source.source_type == "lever_board":
        return list_lever_board_jobs(identifier)
    if source.source_type == "ashby_board":
        return list_ashby_board_jobs(identifier)
    if source.source_type == "portal_feed":
        return list_portal_feed_jobs(identifier)
    if source.source_type == "gmail_alerts":
        if db is None or not profile_id:
            raise DiscoveryServiceError("Gmail alert discovery requires db and profile_id.")
        # identifier is an optional custom Gmail search query.
        return list_gmail_alert_jobs(db, profile_id, query=identifier or None)
    raise DiscoveryServiceError(f"Unsupported discovery source_type: {source.source_type}")


def _import_source_type(discovery_source_type: str) -> str:
    if discovery_source_type == "portal_feed":
        return "portal"
    if discovery_source_type == "gmail_alerts":
        return "gmail"
    return "ats"


def _create_discovery_import_audit(
    db: Session,
    *,
    job_id: str,
    source: DiscoverySource,
    discovered: Any,
) -> None:
    from app.connectors.gmail_alerts import gmail_message_source_url
    from app.models.base import new_uuid, utcnow
    from app.models.job_import import JobImport

    raw = getattr(discovered, "raw_payload", None) or {}
    message_id = raw.get("gmail_message_id") if isinstance(raw, dict) else None
    if source.source_type == "gmail_alerts" and message_id:
        source_url = gmail_message_source_url(str(message_id))
    else:
        source_url = getattr(discovered, "canonical_url", None) or source.identifier

    job_import = JobImport(
        id=new_uuid(),
        job_id=job_id,
        source_type=_import_source_type(source.source_type),
        source_url=source_url,
        original_files_path=None,
        extraction_result={
            "discovery_source_id": source.id,
            "discovery_source_type": source.source_type,
            "discovered_job": discovered.model_dump() if hasattr(discovered, "model_dump") else {},
        },
        extraction_status="extracted",
        review_status="confirmed",
        profile_recommendation=None,
        confirmed_at=utcnow(),
    )
    db.add(job_import)
    db.commit()


def ingest_discovered_job(
    db: Session,
    *,
    profile_id: str,
    source: DiscoverySource,
    discovered: Any,
    min_match_score: float,
) -> dict[str, Any]:
    """Dedupe → JobPosting → JobImport audit → ProfileJobEvaluation (if score gate passes)."""
    from app.services import evaluation_service, job_service
    from app.services.duplicate_service import find_global_duplicate

    match = find_global_duplicate(
        db,
        company_name=discovered.company_name,
        job_title=discovered.job_title,
        location=discovered.location,
        canonical_url=discovered.canonical_url,
        source_job_id=discovered.source_job_id,
    )
    created_job = False
    if match is None:
        job = job_service.create_job_posting(db, **discovered.to_job_create_kwargs())
        created_job = True
    else:
        job = match.job

    _create_discovery_import_audit(db, job_id=job.id, source=source, discovered=discovered)

    profile = db.get(CandidateProfile, profile_id)
    if profile is None:
        raise DiscoveryNotFoundError(f"Profile {profile_id} not found.")

    evaluation_created = False
    scored = evaluation_service.score_profile_against_job(db, profile, job)
    if float(scored["match_score"]) >= float(min_match_score):
        _evaluation, evaluation_created = evaluation_service.create_or_get_evaluation(
            db,
            profile_id=profile_id,
            job_id=job.id,
        )
    return {
        "job_id": job.id,
        "created_job": created_job,
        "evaluation_created": evaluation_created,
        "match_score": scored["match_score"],
    }


def run_discovery_for_profile(
    db: Session,
    profile_id: str,
    *,
    trigger_type: str = "manual",
) -> DiscoveryRunLog:
    """Discovery orchestrator: ATS boards + portals + Gmail alerts → filter → dedupe → evaluate."""
    profile = _require_profile(db, profile_id)
    config = get_or_create_search_config(db, profile_id)
    filters = resolve_search_filters(profile, config)
    log = create_run_log(db, profile_id=profile_id, trigger_type=trigger_type, status="running")

    sources = list(list_sources(db, active_only=True))

    jobs_fetched = 0
    jobs_new = 0
    jobs_duplicate = 0
    errors: list[str] = []

    if not sources:
        return complete_run_log(
            db,
            log.id,
            status="completed",
            jobs_fetched=0,
            jobs_new=0,
            jobs_duplicate=0,
            error_message="No active discovery sources configured.",
        )

    for source in sources:
        try:
            discovered_jobs = fetch_jobs_for_source(source, db=db, profile_id=profile_id)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{source.name}: {exc}")
            continue

        jobs_fetched += len(discovered_jobs)
        for discovered in discovered_jobs:
            if not job_matches_filters(
                discovered,
                keywords=filters["keywords"],
                locations=filters["locations"],
                work_modes=filters["work_modes"],
            ):
                continue
            try:
                result = ingest_discovered_job(
                    db,
                    profile_id=profile_id,
                    source=source,
                    discovered=discovered,
                    min_match_score=filters["min_match_score"],
                )
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{source.name}/{discovered.job_title}: {exc}")
                continue
            if result["created_job"]:
                jobs_new += 1
            else:
                jobs_duplicate += 1

    if errors and (jobs_new or jobs_duplicate or jobs_fetched):
        status = "partial_error"
    elif errors and not (jobs_new or jobs_duplicate or jobs_fetched):
        status = "failed"
    else:
        status = "completed"

    return complete_run_log(
        db,
        log.id,
        status=status,
        jobs_fetched=jobs_fetched,
        jobs_new=jobs_new,
        jobs_duplicate=jobs_duplicate,
        error_message="; ".join(errors)[:4000] if errors else None,
    )


def run_discovery_stub(
    db: Session,
    profile_id: str,
    *,
    trigger_type: str = "manual",
) -> DiscoveryRunLog:
    """Backward-compatible alias — Milestone 2B uses the real orchestrator."""
    return run_discovery_for_profile(db, profile_id, trigger_type=trigger_type)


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
