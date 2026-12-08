"""Health endpoint tests."""

import httpx


async def test_health_endpoint(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_database_health_reports_pragmas(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health/database")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["foreign_keys"] == 1
    assert body["journal_mode"] == "wal"
