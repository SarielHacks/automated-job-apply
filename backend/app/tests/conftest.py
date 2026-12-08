"""Pytest fixtures.

DATABASE_PATH is set before the application engine is imported so tests never
open the repository database under ./data/database.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncGenerator, Generator
from pathlib import Path

_TEST_ROOT = Path(tempfile.mkdtemp(prefix="job_assistant_"))
_TEST_DB = _TEST_ROOT / "database" / "test.db"
_TEST_PROFILES = _TEST_ROOT / "profiles"
_TEST_IMPORTS = _TEST_ROOT / "imports"
_TEST_LOGS = _TEST_ROOT / "logs"
_TEST_SCHEDULER = _TEST_ROOT / "database" / "scheduler.db"
_TEST_DB.parent.mkdir(parents=True, exist_ok=True)
_TEST_PROFILES.mkdir(parents=True, exist_ok=True)
_TEST_IMPORTS.mkdir(parents=True, exist_ok=True)
_TEST_LOGS.mkdir(parents=True, exist_ok=True)
os.environ["DATABASE_PATH"] = str(_TEST_DB)
os.environ["PROFILES_DATA_DIR"] = str(_TEST_PROFILES)
os.environ["IMPORTS_DATA_DIR"] = str(_TEST_IMPORTS)
os.environ["LOGS_DATA_DIR"] = str(_TEST_LOGS)
os.environ["SCHEDULER_JOBSTORE_PATH"] = str(_TEST_SCHEDULER)
os.environ["SCHEDULER_JOBSTORE"] = "memory"
os.environ["DISABLE_SCHEDULER"] = "1"
os.environ["GMAIL_TOKEN_MEMORY_STORE"] = "1"
os.environ["GMAIL_OAUTH_STATE_SECRET"] = "test-gmail-oauth-state-secret"
# Short Chromium path used when the project lives under deep OneDrive trees.
_WINDOWS_BROWSERS = Path(r"C:\pw-browsers")
if "PLAYWRIGHT_BROWSERS_PATH" not in os.environ and _WINDOWS_BROWSERS.exists():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(_WINDOWS_BROWSERS)

import httpx
import pytest
from sqlalchemy.orm import Session

from app.database import SessionLocal, engine, get_db
from app.main import app
from app.models import Base
from app.services.scheduler_service import scheduler_service


@pytest.fixture
def db() -> Generator[Session, None, None]:
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    scheduler_service.reset_for_tests()
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        scheduler_service.reset_for_tests()


@pytest.fixture
async def client(db: Session) -> AsyncGenerator[httpx.AsyncClient, None]:
    def override_get_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_get_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as test_client:
        yield test_client
    app.dependency_overrides.clear()
    scheduler_service.reset_for_tests()
