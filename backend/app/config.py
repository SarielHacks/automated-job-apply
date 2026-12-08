"""Runtime configuration.

Database files live at the repository root (`./data/database`), resolved from
this file so the path does not depend on the process working directory.
Gemini model identifiers and API keys are not configured here.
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
MAX_RESUME_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_IMPORT_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB per image
MAX_IMPORT_PROCESSED_TOTAL_BYTES = 20 * 1024 * 1024  # 20 MB inline payload safeguard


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


def build_database_url(path: Path | None = None) -> str:
    database_path = (path or resolve_database_path()).resolve()
    return "sqlite:///" + database_path.as_posix()
