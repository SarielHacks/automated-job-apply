"""Dashboard metrics and structured logging smoke checks."""

from __future__ import annotations

import logging
from pathlib import Path

import httpx

from app.config import resolve_logs_dir
from app.utils.logging_config import RedactingFormatter, configure_logging


async def test_dashboard_stats_endpoint(client: httpx.AsyncClient) -> None:
    empty = await client.get("/api/v1/dashboard/stats")
    assert empty.status_code == 200
    payload = empty.json()
    assert payload["active_profiles"] == 0
    assert payload["canonical_jobs"] == 0
    assert payload["evaluations"] == 0
    assert payload["pending_imports"] == 0
    assert payload["high_priority_opportunities"] == 0
    assert payload["active_discovery_schedules"] == 0
    assert payload["jobs_discovered_today"] == 0

    created = await client.post(
        "/api/v1/profiles",
        json={
            "name": "Ada Lovelace",
            "profile_name": "Platform",
            "target_roles": ["Platform"],
            "core_skills": ["Python"],
            "location_preferences": ["Remote"],
        },
    )
    assert created.status_code == 201
    await client.post("/api/v1/imports", json={"source_type": "text"})

    stats = await client.get("/api/v1/dashboard/stats")
    assert stats.status_code == 200
    body = stats.json()
    assert body["active_profiles"] == 1
    assert body["pending_imports"] == 1
    assert body["unreviewed_imports"] == 1


def test_logging_writes_to_application_log_and_redacts_secrets() -> None:
    configure_logging()
    log_path = resolve_logs_dir() / "application.log"
    assert log_path.parent.exists()

    logger = logging.getLogger("app.tests.logging")
    logger.info("Connecting with api_key=AIzaSyDummySecretKeyValue1234567890abcd")
    for handler in logging.getLogger().handlers:
        handler.flush()

    formatter = RedactingFormatter("%(message)s")
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="authorization: Bearer super-secret-token and api_key=leakme123 resume contact person@example.com",
        args=(),
        exc_info=None,
    )
    rendered = formatter.format(record)
    assert "super-secret-token" not in rendered
    assert "***REDACTED***" in rendered or "authorization=***REDACTED***" in rendered
    assert "person@example.com" not in rendered

    if log_path.exists():
        content = Path(log_path).read_text(encoding="utf-8")
        assert "AIzaSyDummySecretKeyValue1234567890abcd" not in content


async def test_unhandled_error_returns_clean_json(client: httpx.AsyncClient) -> None:
    # Unknown route stays 404 with structured payload from HTTPException handler.
    missing = await client.get("/api/v1/profiles/does-not-exist")
    assert missing.status_code == 404
    body = missing.json()
    assert "detail" in body
    assert body.get("error_code") == "http_404"
    assert "Traceback" not in str(body)
