"""Duplicate detection, confirm, jobs/evaluations, and tailor-resume tests."""

from __future__ import annotations

from io import BytesIO

import httpx
import pytest
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.gemini_client import clear_overrides, set_api_key_override, set_client_override
from app.ai.schemas.job_extraction import FieldEvidence, JobExtraction, ProfileMatch
from app.models.application import Application
from app.models.evaluation import ProfileJobEvaluation
from app.models.job import JobPosting
from app.utils.text_normalization import canonicalize_url, normalize_company_name


@pytest.fixture(autouse=True)
def _reset_gemini():
    clear_overrides()
    set_api_key_override("test-key")
    yield
    clear_overrides()


def _png() -> bytes:
    image = Image.new("RGB", (32, 24), (1, 2, 3))
    buf = BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


class _FakeModels:
    def __init__(self, extraction: JobExtraction):
        self._extraction = extraction

    def generate_content(self, **kwargs):  # noqa: ANN003
        del kwargs
        return type("R", (), {"parsed": self._extraction, "text": self._extraction.model_dump_json()})()


class _FakeClient:
    def __init__(self, extraction: JobExtraction):
        self.models = _FakeModels(extraction)


def _extraction(**overrides) -> JobExtraction:
    base = JobExtraction(
        job_title="DevOps Engineer",
        company_name="Example Technologies Pvt Ltd",
        location="Remote",
        experience_required="3+ years",
        required_skills=["AWS", "Kubernetes", "Python"],
        preferred_skills=["Terraform"],
        education=None,
        salary_range=None,
        employment_type="Full-time",
        job_description="Operate cloud platforms.",
        recruiter_email=None,
        application_url="https://example.com/jobs/devops?utm_source=linkedin&gh_jid=99",
        posting_date=None,
        extraction_confidence=0.9,
        conflicts_detected=[],
        fields_requiring_review=[],
        field_evidence=[FieldEvidence(field_name="job_title", source_quote="DevOps Engineer")],
        profile_match=ProfileMatch(recommended_profile_id=None, match_score=70, match_reason="skills"),
    )
    data = base.model_dump()
    data.update(overrides)
    return JobExtraction.model_validate(data)


async def _profile(client: httpx.AsyncClient, name: str, profile_name: str, skills: list[str]) -> dict:
    response = await client.post(
        "/api/v1/profiles",
        json={
            "name": name,
            "profile_name": profile_name,
            "target_roles": [profile_name],
            "core_skills": skills,
            "location_preferences": ["Remote"],
        },
    )
    assert response.status_code == 201
    return response.json()


async def _extract_ready_import(client: httpx.AsyncClient, profile_id: str) -> dict:
    set_client_override(_FakeClient(_extraction()))
    created = await client.post("/api/v1/imports", json={"source_type": "image"})
    import_id = created.json()["id"]
    await client.post(
        f"/api/v1/imports/{import_id}/files",
        files=[("files", ("a.png", _png(), "image/png"))],
    )
    extracted = await client.post(f"/api/v1/imports/{import_id}/extract")
    assert extracted.status_code == 200
    reviewed = await client.patch(
        f"/api/v1/imports/{import_id}/review",
        json={
            "job_title": "DevOps Engineer",
            "company_name": "Example Technologies Pvt Ltd",
            "location": "Remote",
            "experience_required": "3+ years",
            "required_skills": ["AWS", "Kubernetes", "Python"],
            "preferred_skills": ["Terraform"],
            "education": None,
            "salary_range": None,
            "employment_type": "Full-time",
            "job_description": "Operate cloud platforms.",
            "recruiter_email": None,
            "application_url": "https://example.com/jobs/devops?utm_source=linkedin&gh_jid=99",
            "posting_date": None,
            "selected_profile_id": profile_id,
        },
    )
    assert reviewed.status_code == 200
    return reviewed.json()


def test_tracking_parameters_are_removed() -> None:
    canon = canonicalize_url(
        "https://Example.com/jobs/1?utm_source=li&fbclid=abc&gh_jid=42&refId=zz"
    )
    assert canon is not None
    assert "utm_source" not in canon
    assert "fbclid" not in canon
    assert "refId" not in canon.lower() and "refid" not in canon.lower()
    assert "gh_jid=42" in canon


def test_similar_company_names_are_normalized() -> None:
    assert normalize_company_name("Example Technologies Pvt Ltd") == normalize_company_name("Example")
    assert "technologies" not in normalize_company_name("Acme Technologies Inc.")


async def test_canonical_url_duplicate_is_detected(client: httpx.AsyncClient, db: Session) -> None:
    profile = await _profile(client, "Godson Vincent", "DevOps", ["AWS", "Kubernetes"])
    first = await _extract_ready_import(client, profile["id"])
    confirmed = await client.post(
        f"/api/v1/imports/{first['id']}/confirm",
        json={"force_create_new": False, "profile_id": profile["id"]},
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["confirmed"] is True
    job_id = confirmed.json()["job"]["id"]

    second = await _extract_ready_import(client, profile["id"])
    # Force same canonical URL path via corrections already set.
    warning = await client.post(
        f"/api/v1/imports/{second['id']}/confirm",
        json={"force_create_new": False, "profile_id": profile["id"]},
    )
    assert warning.status_code == 200
    body = warning.json()
    assert body["confirmed"] is False
    assert body["duplicate_detected"] is True
    assert body["existing_job"]["id"] == job_id
    assert (db.scalar(select(func.count()).select_from(JobPosting)) or 0) == 1


async def test_fuzzy_job_title_match_is_detected(client: httpx.AsyncClient, db: Session) -> None:
    profile = await _profile(client, "Godson Vincent", "DevOps", ["AWS"])
    first = await _extract_ready_import(client, profile["id"])
    await client.post(
        f"/api/v1/imports/{first['id']}/confirm",
        json={"force_create_new": True, "profile_id": profile["id"]},
    )

    set_client_override(
        _FakeClient(
            _extraction(
                job_title="DevOps Engineer",
                company_name="Example",
                application_url="https://other.example/jobs/xyz",
            )
        )
    )
    created = await client.post("/api/v1/imports", json={"source_type": "text"})
    import_id = created.json()["id"]
    await client.post(
        f"/api/v1/imports/{import_id}/text",
        json={"text": "DevOps Engineer at Example Remote AWS Kubernetes"},
    )
    extracted = await client.post(f"/api/v1/imports/{import_id}/extract-text")
    assert extracted.status_code == 200
    await client.patch(
        f"/api/v1/imports/{import_id}/review",
        json={
            "job_title": "DevOps Engineer",
            "company_name": "Example",
            "location": "Remote",
            "experience_required": None,
            "required_skills": ["AWS"],
            "preferred_skills": [],
            "education": None,
            "salary_range": None,
            "employment_type": None,
            "job_description": "x",
            "recruiter_email": None,
            "application_url": "https://other.example/jobs/xyz",
            "posting_date": None,
            "selected_profile_id": profile["id"],
        },
    )
    warning = await client.post(
        f"/api/v1/imports/{import_id}/confirm",
        json={"profile_id": profile["id"]},
    )
    assert warning.status_code == 200
    assert warning.json()["duplicate_detected"] is True
    assert warning.json()["match_type"] in {"fuzzy", "canonical_url", "source_job_id"}


async def test_same_job_from_different_sources_is_reused(client: httpx.AsyncClient, db: Session) -> None:
    profile = await _profile(client, "Godson Vincent", "DevOps", ["AWS", "Kubernetes"])
    first = await _extract_ready_import(client, profile["id"])
    confirmed = await client.post(
        f"/api/v1/imports/{first['id']}/confirm",
        json={"profile_id": profile["id"]},
    )
    job_id = confirmed.json()["job"]["id"]

    second = await _extract_ready_import(client, profile["id"])
    reused = await client.post(
        f"/api/v1/imports/{second['id']}/confirm",
        json={"use_existing_job_id": job_id, "profile_id": profile["id"]},
    )
    assert reused.status_code == 200
    assert reused.json()["confirmed"] is True
    assert reused.json()["job"]["id"] == job_id
    assert (db.scalar(select(func.count()).select_from(JobPosting)) or 0) == 1


async def test_same_job_can_be_linked_to_second_profile(client: httpx.AsyncClient, db: Session) -> None:
    profile_a = await _profile(client, "Godson Vincent", "DevOps", ["AWS", "Kubernetes", "Python"])
    profile_b = await _profile(client, "Jeslin Elsa Shaiju", "Cybersecurity", ["VAPT", "Burp"])
    first = await _extract_ready_import(client, profile_a["id"])
    confirmed = await client.post(
        f"/api/v1/imports/{first['id']}/confirm",
        json={"profile_id": profile_a["id"]},
    )
    job_id = confirmed.json()["job"]["id"]

    evaluated = await client.post(f"/api/v1/jobs/{job_id}/evaluate/{profile_b['id']}")
    assert evaluated.status_code == 200
    assert evaluated.json()["profile_id"] == profile_b["id"]
    assert (db.scalar(select(func.count()).select_from(ProfileJobEvaluation)) or 0) == 2


async def test_same_profile_duplicate_evaluation_is_prevented(
    client: httpx.AsyncClient, db: Session
) -> None:
    profile = await _profile(client, "Godson Vincent", "DevOps", ["AWS"])
    first = await _extract_ready_import(client, profile["id"])
    confirmed = await client.post(
        f"/api/v1/imports/{first['id']}/confirm",
        json={"profile_id": profile["id"]},
    )
    job_id = confirmed.json()["job"]["id"]
    evaluation_id = confirmed.json()["evaluation"]["id"]

    again = await client.post(f"/api/v1/jobs/{job_id}/evaluate/{profile['id']}")
    assert again.status_code == 200
    assert again.json()["id"] == evaluation_id
    assert (db.scalar(select(func.count()).select_from(ProfileJobEvaluation)) or 0) == 1


async def test_existing_application_is_returned(client: httpx.AsyncClient, db: Session) -> None:
    profile = await _profile(client, "Godson Vincent", "DevOps", ["AWS"])
    first = await _extract_ready_import(client, profile["id"])
    confirmed = await client.post(
        f"/api/v1/imports/{first['id']}/confirm",
        json={"profile_id": profile["id"]},
    )
    evaluation_id = confirmed.json()["evaluation"]["id"]
    job_id = confirmed.json()["job"]["id"]

    app = Application(
        evaluation_id=evaluation_id,
        application_status="draft",
        application_method="manual",
        verification_status="unverified",
    )
    db.add(app)
    db.commit()

    second = await _extract_ready_import(client, profile["id"])
    warning = await client.post(
        f"/api/v1/imports/{second['id']}/confirm",
        json={"profile_id": profile["id"]},
    )
    assert warning.status_code == 200
    assert warning.json()["existing_application"]["id"] == app.id
    assert warning.json()["existing_job"]["id"] == job_id


async def test_resume_version_is_linked_to_source_job(client: httpx.AsyncClient) -> None:
    profile = await _profile(client, "Godson Vincent", "DevOps", ["AWS", "Kubernetes", "Python"])
    # Upload a resume for tailoring source facts.
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (40, 40),
        "Godson Vincent\ngodson@example.com\nSkills\nCloud: AWS, Kubernetes, Python\nExperience\nDevOps at Example | 2023 - Present\n- Built pipelines",
    )
    pdf = doc.tobytes()
    doc.close()
    uploaded = await client.post(
        f"/api/v1/profiles/{profile['id']}/resumes",
        files={"file": ("r.pdf", pdf, "application/pdf")},
    )
    assert uploaded.status_code == 201

    first = await _extract_ready_import(client, profile["id"])
    confirmed = await client.post(
        f"/api/v1/imports/{first['id']}/confirm",
        json={"profile_id": profile["id"]},
    )
    evaluation_id = confirmed.json()["evaluation"]["id"]
    tailored = await client.post(f"/api/v1/evaluations/{evaluation_id}/tailor-resume")
    assert tailored.status_code == 200
    resume = tailored.json()["resume"]
    assert resume["version_type"] == "job_specific"
    assert resume["source_job_id"] == confirmed.json()["job"]["id"]
    assert resume["is_original"] is False


async def test_profile_evaluations_are_isolated(client: httpx.AsyncClient) -> None:
    profile_a = await _profile(client, "Godson Vincent", "DevOps", ["AWS"])
    profile_b = await _profile(client, "Jeslin Elsa Shaiju", "Cybersecurity", ["VAPT"])
    first = await _extract_ready_import(client, profile_a["id"])
    confirmed = await client.post(
        f"/api/v1/imports/{first['id']}/confirm",
        json={"profile_id": profile_a["id"]},
    )
    job_id = confirmed.json()["job"]["id"]
    await client.post(f"/api/v1/jobs/{job_id}/evaluate/{profile_b['id']}")

    list_a = await client.get(f"/api/v1/profiles/{profile_a['id']}/evaluations")
    list_b = await client.get(f"/api/v1/profiles/{profile_b['id']}/evaluations")
    assert list_a.status_code == 200 and list_b.status_code == 200
    assert all(item["profile_id"] == profile_a["id"] for item in list_a.json())
    assert all(item["profile_id"] == profile_b["id"] for item in list_b.json())
