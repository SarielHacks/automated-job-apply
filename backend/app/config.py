"""Runtime configuration.

Database files live at the repository root (`./data/database`), resolved from
this file so the path does not depend on the process working directory.

Gemini API keys are stored in the OS keyring (never in .env / source).
Model IDs are configurable via environment without hardcoding in business logic.
"""

from __future__ import annotations

import os
from pathlib import Path

# backend/app/config.py -> repository root
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
DATABASE_DIR = DATA_DIR / "database"
DEFAULT_DATABASE_PATH = DATABASE_DIR / "application.db"
DEFAULT_PROFILES_DIR = DATA_DIR / "profiles"
DEFAULT_IMPORTS_DIR = DATA_DIR / "imports"
DEFAULT_LOGS_DIR = DATA_DIR / "logs"
DEFAULT_SCHEDULER_DB_PATH = DATABASE_DIR / "scheduler.db"
MAX_RESUME_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_IMPORT_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB per image
MAX_IMPORT_PROCESSED_TOTAL_BYTES = 20 * 1024 * 1024  # 20 MB inline payload safeguard

# OS keyring identifiers for the Gemini API key (no secret values here).
KEYRING_SERVICE_NAME = "job-assistant"
KEYRING_GEMINI_USERNAME = "gemini-api-key"

# Configurable model ID — override with GEMINI_MODEL_ID without touching business logic.
DEFAULT_GEMINI_MODEL_ID = "gemini-3.5-flash-lite"


def resolve_gemini_model_id() -> str:
    return os.environ.get("GEMINI_MODEL_ID", DEFAULT_GEMINI_MODEL_ID).strip() or DEFAULT_GEMINI_MODEL_ID



def resolve_database_path() -> Path:
    """Return the SQLite file path and ensure its parent directory exists."""
    override = os.environ.get("DATABASE_PATH")
    path = Path(override) if override else DEFAULT_DATABASE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def resolve_profiles_dir() -> Path:
    """Return the profiles artifact directory (overrideable for tests)."""
    override = os.environ.get("PROFILES_DATA_DIR")
    path = Path(override) if override else DEFAULT_PROFILES_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_imports_dir() -> Path:
    """Return the job-import artifact directory (overrideable for tests)."""
    override = os.environ.get("IMPORTS_DATA_DIR")
    path = Path(override) if override else DEFAULT_IMPORTS_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_logs_dir() -> Path:
    """Return the application logs directory (overrideable for tests)."""
    override = os.environ.get("LOGS_DATA_DIR")
    path = Path(override) if override else DEFAULT_LOGS_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_scheduler_db_path() -> Path:
    """Return the APScheduler SQLite jobstore path (overrideable for tests)."""
    override = os.environ.get("SCHEDULER_JOBSTORE_PATH")
    path = Path(override) if override else DEFAULT_SCHEDULER_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def scheduler_disabled() -> bool:
    """When true, FastAPI lifespan skips starting APScheduler (used by pytest)."""
    return os.environ.get("DISABLE_SCHEDULER", "").strip().lower() in {"1", "true", "yes"}


def build_database_url(path: Path | None = None) -> str:
    database_path = (path or resolve_database_path()).resolve()
    return "sqlite:///" + database_path.as_posix()
