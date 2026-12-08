"""Milestone 2C Gmail OAuth + alert connector tests (fully mocked)."""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy.orm import Session

from app.connectors import gmail_alerts
from app.connectors.base import DiscoveredJob
from app.services import gmail_oauth_service
from app.utils.url_security import UnsafeUrlError


@pytest.fixture(autouse=True)
def _reset_gmail_overrides():
    gmail_oauth_service.clear_test_overrides()
    gmail_alerts.clear_gmail_list_override()
    gmail_oauth_service.set_client_override(
        {"client_id": "test-client-id.apps.googleusercontent.com", "client_secret": "test-secret"}
    )
    gmail_oauth_service.set_state_signing_override("unit-test-state-secret")
    yield
    gmail_oauth_service.clear_test_overrides()
    gmail_alerts.clear_gmail_list_override()


async def _profile(client: httpx.AsyncClient) -> dict:
    response = await client.post(
        "/api/v1/profiles",
        json={
            "name": "Godson Vincent",
            "profile_name": "DevOps/Cloud",
            "target_roles": ["DevOps"],
            "core_skills": ["AWS"],
            "location_preferences": ["Remote"],
        },
    )
    assert response.status_code == 201
    return response.json()


def test_gmail_tokens_stay_in_keyring_memory_store_not_sqlite(db: Session) -> None:
    profile_id = "profile-a"
    gmail_oauth_service._write_token_json(
        profile_id,
        {
            "token": "access-token",
            "refresh_token": "refresh-token",
            "token_uri": "https://oauth2.googleapis.com/token",
            "client_id": "cid",
            "client_secret": "csecret",
            "scopes": ["https://www.googleapis.com/auth/gmail.readonly"],
            "expiry": None,
            "email": "user@example.com",
        },
    )
    status = gmail_oauth_service.get_connection_status(profile_id)
    assert status["connected"] is True
    assert status["email"] == "user@example.com"
    assert status["keyring_service"] == f"job-assistant-gmail-{profile_id}"

    # Ensure no gmail token columns exist on candidate_profiles / discovery tables.
    from sqlalchemy import inspect

    from app.database import engine

    tables = {t: {c["name"] for c in inspect(engine).get_columns(t)} for t in inspect(engine).get_table_names()}
    for table_name, columns in tables.items():
        assert "access_token" not in columns
        assert "refresh_token" not in columns
        assert "gmail_token" not in columns


async def test_gmail_connect_status_disconnect_flow(client: httpx.AsyncClient) -> None:
    profile = await _profile(client)
    profile_id = profile["id"]

    connect = await client.get(f"/api/v1/profiles/{profile_id}/gmail/connect")
    assert connect.status_code == 200
    body = connect.json()
    assert "accounts.google.com" in body["authorization_url"]
    assert body["redirect_uri"].endswith(f"/profiles/{profile_id}/gmail/callback")
    assert "gmail.readonly" in body["scopes"][0]

    status = await client.get(f"/api/v1/profiles/{profile_id}/gmail/status")
    assert status.status_code == 200
    assert status.json()["connected"] is False

    # Simulate a successful token persist (callback exchange is mocked at service layer).
    gmail_oauth_service._write_token_json(
        profile_id,
        {
            "token": "access",
            "refresh_token": "refresh",
            "token_uri": "https://oauth2.googleapis.com/token",
            "client_id": "cid",
            "client_secret": "sec",
            "scopes": ["https://www.googleapis.com/auth/gmail.readonly"],
            "expiry": None,
            "email": "godson@example.com",
        },
    )
    connected = await client.get(f"/api/v1/profiles/{profile_id}/gmail/status")
    assert connected.json()["connected"] is True
    assert connected.json()["email"] == "godson@example.com"

    disconnected = await client.delete(f"/api/v1/profiles/{profile_id}/gmail/disconnect")
    assert disconnected.status_code == 200
    assert disconnected.json()["connected"] is False


def test_auth_walled_vs_public_ats_classification() -> None:
    assert gmail_alerts.is_auth_walled_url("https://www.linkedin.com/jobs/view/123")
    assert gmail_alerts.is_auth_walled_url("https://www.naukri.com/job-listings-abc")
    assert gmail_alerts.is_public_ats_url("https://boards.greenhouse.io/acme/jobs/99")
    assert gmail_alerts.is_public_ats_url("https://jobs.lever.co/acme/abcd")
    assert not gmail_alerts.is_public_ats_url("https://www.linkedin.com/jobs/view/123")


def test_resolve_alert_url_uses_gemini_for_auth_walled(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.ai.schemas.job_extraction import FieldEvidence, JobExtraction, ProfileMatch

    def _fake_extract(text, profile_summaries, **kwargs):  # noqa: ANN001
        return JobExtraction(
            job_title="Security Engineer",
            company_name="AlertCo",
            location="Remote",
            experience_required=None,
            required_skills=["VAPT"],
            preferred_skills=[],
            education=None,
            salary_range=None,
            employment_type="Full-time",
            job_description="VAPT role from LinkedIn alert card",
            recruiter_email=None,
            application_url="https://www.linkedin.com/jobs/view/99",
            posting_date=None,
            extraction_confidence=0.8,
            conflicts_detected=[],
            fields_requiring_review=[],
            field_evidence=[FieldEvidence(field_name="job_title", source_quote="Security Engineer")],
            profile_match=ProfileMatch(recommended_profile_id=None, match_score=50, match_reason="skills"),
        )

    monkeypatch.setattr("app.ai.gemini_client.extract_from_text", _fake_extract)
    job = gmail_alerts.resolve_alert_url_to_job(
        "https://www.linkedin.com/jobs/view/99",
        snippet="Security Engineer at AlertCo — Remote — Apply now",
        message_id="m1",
        index=0,
    )
    assert job is not None
    assert job.company_name == "AlertCo"
    assert job.job_title == "Security Engineer"
    assert job.raw_payload.get("source") == "gemini_email_snippet"


def test_resolve_alert_url_uses_connector_for_public_ats(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.connectors.base import ConnectorJobPayload

    class _FakeConnector:
        def fetch(self, url: str) -> ConnectorJobPayload:
            return ConnectorJobPayload(
                source_type="ats",
                source_job_id="greenhouse:acme:1",
                canonical_url=url,
                company_name="Acme",
                job_title="DevOps Engineer",
                location="Remote",
                job_description="AWS Kubernetes",
                application_url=url,
            )

    monkeypatch.setattr("app.connectors.detect_connector", lambda url: _FakeConnector())
    job = gmail_alerts.resolve_alert_url_to_job(
        "https://boards.greenhouse.io/acme/jobs/1",
        snippet="",
        message_id="m2",
        index=0,
    )
    assert job is not None
    assert job.source_job_id == "greenhouse:acme:1"
    assert job.job_title == "DevOps Engineer"


async def test_gmail_alert_discovery_marks_message_processed(
    client: httpx.AsyncClient,
    db: Session,
) -> None:
    profile = await _profile(client)
    await client.post(
        "/api/v1/discovery/sources",
        json={
            "source_type": "gmail_alerts",
            "name": "Alerts",
            "identifier": "newer_than:7d subject:job",
            "is_active": True,
        },
    )
    await client.put(
        f"/api/v1/profiles/{profile['id']}/search-config",
        json={"keywords": ["DevOps"], "locations": ["Remote"], "work_modes": ["remote"], "min_match_score": 10},
    )

    def _fake_list(db_session, profile_id, query=None, max_messages=25):  # noqa: ANN001
        return [
            DiscoveredJob(
                source_job_id="gmail:msg-42:x",
                canonical_url="https://boards.greenhouse.io/acme/jobs/42",
                company_name="Acme",
                job_title="DevOps Engineer",
                location="Remote",
                work_mode="remote",
                required_skills=["AWS"],
                job_description="DevOps AWS Kubernetes",
                raw_payload={"gmail_message_id": "msg-42"},
            )
        ]

    gmail_alerts.set_gmail_list_override(_fake_list)
    first = await client.post(f"/api/v1/profiles/{profile['id']}/discovery/run-now")
    assert first.status_code == 200
    assert first.json()["jobs_new"] == 1
    assert gmail_alerts.is_gmail_message_processed(db, "msg-42") is True

    # Second poll should skip the same Gmail message via JobImport.source_url marker.
    def _fake_list_empty(db_session, profile_id, query=None, max_messages=25):  # noqa: ANN001
        # Simulate connector itself skipping processed messages.
        assert gmail_alerts.is_gmail_message_processed(db_session, "msg-42")
        return []

    gmail_alerts.set_gmail_list_override(_fake_list_empty)
    second = await client.post(f"/api/v1/profiles/{profile['id']}/discovery/run-now")
    assert second.status_code == 200
    assert second.json()["jobs_fetched"] == 0
