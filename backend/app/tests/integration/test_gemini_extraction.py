"""Milestone 1E Gemini extraction/review tests with mocked Gemini responses."""

from __future__ import annotations

from io import BytesIO
from typing import Any

import httpx
import pytest
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.gemini_client import clear_overrides, set_api_key_override, set_client_override
from app.ai.schemas.job_extraction import FieldEvidence, JobExtraction, ProfileMatch
from app.models.job import JobPosting
from app.models.job_import import JobImport


@pytest.fixture(autouse=True)
def _reset_gemini_overrides():
    clear_overrides()
    set_api_key_override("test-api-key-not-real")
    yield
    clear_overrides()


def _png_bytes() -> bytes:
    image = Image.new("RGB", (48, 32), (12, 90, 180))
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _sample_extraction(**overrides: Any) -> JobExtraction:
    base = JobExtraction(
        job_title="DevOps Engineer",
        company_name="Example Corp",
        location="Remote",
        experience_required="3+ years",
        required_skills=["AWS", "Kubernetes"],
        preferred_skills=["Terraform"],
        education=None,
        salary_range=None,
        employment_type="Full-time",
        job_description="Build and operate cloud platforms.",
        recruiter_email=None,
        application_url="https://example.com/jobs/1",
        posting_date="2026-03-01",
        extraction_confidence=0.86,
        conflicts_detected=["Slide 1 lists Hybrid; Slide 2 lists Remote"],
        fields_requiring_review=["salary_range", "recruiter_email"],
        field_evidence=[
            FieldEvidence(field_name="job_title", source_quote="Slide 1: DevOps Engineer"),
            FieldEvidence(field_name="company_name", source_quote="Slide 1: Example Corp"),
        ],
        profile_match=ProfileMatch(
            recommended_profile_id=None,
            match_score=72.0,
            match_reason="Overlaps with cloud/devops skills",
        ),
    )
    data = base.model_dump()
    data.update(overrides)
    return JobExtraction.model_validate(data)


class _FakeModels:
    def __init__(self, extraction: JobExtraction | Exception):
        self._extraction = extraction

    def generate_content(self, **kwargs):  # noqa: ANN003
        del kwargs
        if isinstance(self._extraction, Exception):
            raise self._extraction
        return type("Resp", (), {"parsed": self._extraction, "text": self._extraction.model_dump_json()})()


class _FakeClient:
    def __init__(self, extraction: JobExtraction | Exception):
        self.models = _FakeModels(extraction)


async def _create_profile(client: httpx.AsyncClient, profile_id_hint: str | None = None) -> dict:
    del profile_id_hint
    response = await client.post(
        "/api/v1/profiles",
        json={
            "name": "Godson Vincent",
            "profile_name": "DevOps",
            "target_roles": ["DevOps Engineer"],
            "core_skills": ["AWS", "Kubernetes"],
            "location_preferences": ["Remote"],
        },
    )
    assert response.status_code == 201
    return response.json()


async def _image_import(client: httpx.AsyncClient) -> dict:
    created = await client.post("/api/v1/imports", json={"source_type": "image"})
    assert created.status_code == 201
    import_id = created.json()["id"]
    uploaded = await client.post(
        f"/api/v1/imports/{import_id}/files",
        files=[("files", ("slide.png", _png_bytes(), "image/png"))],
    )
    assert uploaded.status_code == 200
    return uploaded.json()


async def test_valid_extraction_matches_pydantic_schema(client: httpx.AsyncClient) -> None:
    set_client_override(_FakeClient(_sample_extraction()))
    body = await _image_import(client)
    extracted = await client.post(f"/api/v1/imports/{body['id']}/extract")
    assert extracted.status_code == 200
    payload = extracted.json()
    assert payload["extraction_status"] == "extracted"
    assert payload["job_id"] is None
    result = JobExtraction.model_validate(payload["extraction_result"])
    assert result.job_title == "DevOps Engineer"
    assert result.company_name == "Example Corp"


async def test_extraction_includes_field_evidence(client: httpx.AsyncClient) -> None:
    set_client_override(_FakeClient(_sample_extraction()))
    body = await _image_import(client)
    extracted = await client.post(f"/api/v1/imports/{body['id']}/extract")
    assert extracted.status_code == 200
    evidence = extracted.json()["extraction_result"]["field_evidence"]
    assert evidence
    assert evidence[0]["field_name"] == "job_title"
    assert "Slide" in evidence[0]["source_quote"]


async def test_extraction_conflicts_are_preserved(client: httpx.AsyncClient) -> None:
    set_client_override(
        _FakeClient(
            _sample_extraction(
                conflicts_detected=["Slide 1 salary $100k; Slide 2 salary $120k"],
            )
        )
    )
    body = await _image_import(client)
    extracted = await client.post(f"/api/v1/imports/{body['id']}/extract")
    assert extracted.status_code == 200
    conflicts = extracted.json()["extraction_result"]["conflicts_detected"]
    assert any("salary" in item.lower() for item in conflicts)


async def test_missing_fields_remain_unknown(client: httpx.AsyncClient) -> None:
    set_client_override(
        _FakeClient(
            _sample_extraction(
                salary_range=None,
                recruiter_email=None,
                education=None,
                fields_requiring_review=["salary_range", "recruiter_email", "education"],
            )
        )
    )
    body = await _image_import(client)
    extracted = await client.post(f"/api/v1/imports/{body['id']}/extract")
    assert extracted.status_code == 200
    result = extracted.json()["extraction_result"]
    assert result["salary_range"] is None
    assert result["recruiter_email"] is None
    assert result["education"] is None
    assert "salary_range" in result["fields_requiring_review"]


async def test_invalid_profile_recommendation_is_rejected(client: httpx.AsyncClient) -> None:
    await _create_profile(client)
    set_client_override(
        _FakeClient(
            _sample_extraction(
                profile_match={
                    "recommended_profile_id": "00000000-0000-0000-0000-000000000099",
                    "match_score": 88.0,
                    "match_reason": "Model hallucinated an ID",
                }
            )
        )
    )
    body = await _image_import(client)
    extracted = await client.post(f"/api/v1/imports/{body['id']}/extract")
    assert extracted.status_code == 200
    recommendation = extracted.json()["profile_recommendation"]
    assert recommendation is not None
    assert recommendation["recommended_profile_id"] is None
    assert recommendation.get("validation_rejected") is True


async def test_invalid_gemini_response_does_not_create_job(
    client: httpx.AsyncClient,
    db: Session,
) -> None:
    class Boom(Exception):
        pass

    set_client_override(_FakeClient(Boom("schema mismatch")))
    body = await _image_import(client)
    jobs_before = db.scalar(select(func.count()).select_from(JobPosting)) or 0

    extracted = await client.post(f"/api/v1/imports/{body['id']}/extract")
    assert extracted.status_code == 400

    jobs_after = db.scalar(select(func.count()).select_from(JobPosting)) or 0
    assert jobs_after == jobs_before

    row = db.get(JobImport, body["id"])
    assert row is not None
    assert row.job_id is None
    assert row.extraction_status == "failed"


async def test_review_patch_saves_user_corrections(client: httpx.AsyncClient, db: Session) -> None:
    profile = await _create_profile(client)
    set_client_override(_FakeClient(_sample_extraction()))
    body = await _image_import(client)
    extracted = await client.post(f"/api/v1/imports/{body['id']}/extract")
    assert extracted.status_code == 200
    original = extracted.json()["extraction_result"]

    reviewed = await client.patch(
        f"/api/v1/imports/{body['id']}/review",
        json={
            "job_title": "Senior DevOps Engineer",
            "company_name": "Example Corp",
            "location": "Kochi / Remote",
            "experience_required": "4+ years",
            "required_skills": ["AWS", "Kubernetes", "Python"],
            "preferred_skills": ["Terraform"],
            "education": None,
            "salary_range": None,
            "employment_type": "Full-time",
            "job_description": "Updated description",
            "recruiter_email": "jobs@example.com",
            "application_url": "https://example.com/jobs/1",
            "posting_date": "2026-03-01",
            "selected_profile_id": profile["id"],
        },
    )
    assert reviewed.status_code == 200
    payload = reviewed.json()
    assert payload["review_status"] == "reviewed"
    assert payload["job_id"] is None
    assert payload["extraction_result"]["job_title"] == original["job_title"]  # audit preserved
    assert payload["user_corrections"]["job_title"] == "Senior DevOps Engineer"
    assert payload["user_corrections"]["selected_profile_id"] == profile["id"]
    assert (db.scalar(select(func.count()).select_from(JobPosting)) or 0) == 0
