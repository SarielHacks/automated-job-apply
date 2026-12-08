"""APScheduler foundation for per-profile discovery schedules (Milestone 2A)."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone

from apscheduler.jobstores.memory import MemoryJobStore
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.orm import Session

from app.config import build_database_url, resolve_scheduler_db_path, scheduler_disabled
from app.database import SessionLocal
from app.models.base import utcnow
from app.models.discovery import ProfileSearchConfig
from app.services import discovery_service
from app.services.discovery_service import DiscoveryNotFoundError, DiscoveryServiceError

logger = logging.getLogger(__name__)


def job_id_for_profile(profile_id: str) -> str:
    return f"discovery_profile_{profile_id}"


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


class SchedulerService:
    """Wraps AsyncIOScheduler with SQLite (or in-memory) job persistence."""

    def __init__(self) -> None:
        self._scheduler: AsyncIOScheduler | None = None

    @property
    def scheduler(self) -> AsyncIOScheduler:
        if self._scheduler is None:
            self._scheduler = self._build_scheduler()
        return self._scheduler

    def _build_scheduler(self) -> AsyncIOScheduler:
        store_mode = (os.environ.get("SCHEDULER_JOBSTORE") or "sqlite").strip().lower()
        if store_mode in {"memory", "mem"}:
            jobstores: dict = {"default": MemoryJobStore()}
        else:
            path = resolve_scheduler_db_path()
            jobstores = {"default": SQLAlchemyJobStore(url=build_database_url(path))}
        return AsyncIOScheduler(
            jobstores=jobstores,
            timezone=timezone.utc,
            job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 60},
        )

    def start(self) -> None:
        if scheduler_disabled():
            logger.info("Scheduler start skipped (DISABLE_SCHEDULER is set).")
            return
        sched = self.scheduler
        if not sched.running:
            sched.start()
            logger.info("APScheduler started.")
            self.restore_enabled_schedules()

    def shutdown(self, wait: bool = False) -> None:
        if self._scheduler is not None and self._scheduler.running:
            self._scheduler.shutdown(wait=wait)
            logger.info("APScheduler shut down.")
        self._scheduler = None

    def ensure_running(self) -> None:
        """Start the scheduler when routes/tests need it (including under DISABLE_SCHEDULER)."""
        sched = self.scheduler
        if not sched.running:
            sched.start()

    def reset_for_tests(self) -> None:
        """Tear down scheduler state between tests."""
        self.shutdown(wait=False)

    def restore_enabled_schedules(self) -> None:
        from sqlalchemy import select

        db = SessionLocal()
        try:
            configs = list(
                db.scalars(
                    select(ProfileSearchConfig).where(
                        ProfileSearchConfig.is_enabled.is_(True),
                        ProfileSearchConfig.is_paused.is_(False),
                    )
                ).all()
            )
            for config in configs:
                try:
                    self._upsert_job(config.profile_id, config.interval_minutes, paused=False)
                    next_run = self._job_next_run(config.profile_id)
                    discovery_service.sync_schedule_timestamps(
                        db,
                        config.profile_id,
                        next_run_at=next_run,
                        clear_next=next_run is None,
                    )
                except Exception:  # noqa: BLE001
                    logger.exception("Failed to restore schedule for profile %s", config.profile_id)
        finally:
            db.close()

    def enable_profile_schedule(self, db: Session, profile_id: str) -> ProfileSearchConfig:
        self.ensure_running()
        config = discovery_service.get_or_create_search_config(db, profile_id)
        config.is_enabled = True
        config.is_paused = False
        db.add(config)
        db.commit()
        db.refresh(config)
        self._upsert_job(profile_id, config.interval_minutes, paused=False)
        next_run = self._job_next_run(profile_id)
        return discovery_service.sync_schedule_timestamps(
            db,
            profile_id,
            next_run_at=next_run,
            clear_next=next_run is None,
        )

    def disable_profile_schedule(self, db: Session, profile_id: str) -> ProfileSearchConfig:
        self.ensure_running()
        config = discovery_service.get_or_create_search_config(db, profile_id)
        config.is_enabled = False
        config.is_paused = False
        config.next_run_at = None
        db.add(config)
        db.commit()
        db.refresh(config)
        self._remove_job(profile_id)
        return config

    def pause_profile_schedule(self, db: Session, profile_id: str) -> ProfileSearchConfig:
        self.ensure_running()
        config = discovery_service.get_or_create_search_config(db, profile_id)
        if not config.is_enabled:
            raise DiscoveryServiceError("Scheduler is not enabled for this profile.")
        config.is_paused = True
        db.add(config)
        db.commit()
        jid = job_id_for_profile(profile_id)
        if self.scheduler.get_job(jid) is not None:
            self.scheduler.pause_job(jid)
        return discovery_service.sync_schedule_timestamps(db, profile_id, clear_next=True)

    def resume_profile_schedule(self, db: Session, profile_id: str) -> ProfileSearchConfig:
        self.ensure_running()
        config = discovery_service.get_or_create_search_config(db, profile_id)
        if not config.is_enabled:
            raise DiscoveryServiceError("Scheduler is not enabled for this profile.")
        config.is_paused = False
        db.add(config)
        db.commit()
        jid = job_id_for_profile(profile_id)
        job = self.scheduler.get_job(jid)
        if job is None:
            self._upsert_job(profile_id, config.interval_minutes, paused=False)
        else:
            self.scheduler.resume_job(jid)
        next_run = self._job_next_run(profile_id)
        return discovery_service.sync_schedule_timestamps(
            db,
            profile_id,
            next_run_at=next_run,
            clear_next=next_run is None,
        )

    def trigger_manual_run(self, db: Session, profile_id: str):
        """Execute discovery orchestrator immediately and update schedule timestamps."""
        self.ensure_running()
        discovery_service.get_or_create_search_config(db, profile_id)
        log = discovery_service.run_discovery_for_profile(db, profile_id, trigger_type="manual")
        next_run = self._job_next_run(profile_id)
        discovery_service.sync_schedule_timestamps(
            db,
            profile_id,
            last_run_at=utcnow(),
            next_run_at=next_run,
            clear_next=next_run is None,
        )
        return log

    def _upsert_job(self, profile_id: str, interval_minutes: int, *, paused: bool) -> None:
        trigger = IntervalTrigger(minutes=max(15, int(interval_minutes)), timezone=timezone.utc)
        jid = job_id_for_profile(profile_id)
        existing = self.scheduler.get_job(jid)
        if existing is not None:
            self.scheduler.reschedule_job(jid, trigger=trigger)
        else:
            self.scheduler.add_job(
                scheduled_discovery_job,
                trigger=trigger,
                id=jid,
                kwargs={"profile_id": profile_id},
                replace_existing=True,
            )
        if paused:
            self.scheduler.pause_job(jid)

    def _remove_job(self, profile_id: str) -> None:
        jid = job_id_for_profile(profile_id)
        if self.scheduler.get_job(jid) is not None:
            self.scheduler.remove_job(jid)

    def _job_next_run(self, profile_id: str) -> datetime | None:
        job = self.scheduler.get_job(job_id_for_profile(profile_id))
        if job is None:
            return None
        return _aware(job.next_run_time)


scheduler_service = SchedulerService()


def scheduled_discovery_job(profile_id: str) -> None:
    """APScheduler entrypoint — runs the Milestone 2B discovery orchestrator."""
    db = SessionLocal()
    try:
        config = discovery_service.get_or_create_search_config(db, profile_id)
        if not config.is_enabled or config.is_paused:
            logger.info("Skipping scheduled discovery for %s (disabled/paused).", profile_id)
            return
        discovery_service.run_discovery_for_profile(db, profile_id, trigger_type="scheduled")
        next_run = scheduler_service._job_next_run(profile_id)
        discovery_service.sync_schedule_timestamps(
            db,
            profile_id,
            last_run_at=utcnow(),
            next_run_at=next_run,
            clear_next=next_run is None,
        )
    except DiscoveryNotFoundError:
        logger.warning("Scheduled discovery skipped; profile %s missing.", profile_id)
    except Exception:  # noqa: BLE001
        logger.exception("Scheduled discovery failed for profile %s", profile_id)
        try:
            discovery_service.create_run_log(
                db,
                profile_id=profile_id,
                trigger_type="scheduled",
                status="failed",
                error_message="Scheduled discovery orchestrator failed.",
            )
        except Exception:  # noqa: BLE001
            logger.exception("Could not persist failed DiscoveryRunLog for %s", profile_id)
    finally:
        db.close()
