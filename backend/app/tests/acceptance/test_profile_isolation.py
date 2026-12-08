"""Section 12.2 cross-profile ownership acceptance checks."""

from __future__ import annotations

from io import BytesIO

import fitz
import httpx
import pytest
from sqlalchemy.orm import Session

from app.services.application_service import (
    ApplicationServiceError,
    attach_resume_to_application,
    create_application,
)


def _pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((40, 40), text)
    payload = doc.tobytes()
    doc.close()
    return payload


async def _create_profile(client: httpx.AsyncClient, name: str, profile_name: str, skills: list[str]) -> dict:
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


async def test_resume_cannot_be_attached_to_another_profiles_application(
    client: httpx.AsyncClient,
    db: Session,
) -> None:
    profile_a = await _create_profile(client, "Godson Vincent", "DevOps/Cloud", ["AWS", "Kubernetes"])
    profile_b = await _create_profile(client, "Jeslin Elsa Shaiju", "Cybersecurity/VAPT", ["VAPT", "Burp"])

    upload_a = await client.post(
        f"/api/v1/profiles/{profile_a['id']}/resumes",
        files={"file": ("a.pdf", _pdf_bytes("Godson\ngodson@example.com\nAWS Kubernetes"), "application/pdf")},
    )
    assert upload_a.status_code == 201
    resume_a_id = upload_a.json()["id"]

    upload_b = await client.post(
        f"/api/v1/profiles/{profile_b['id']}/resumes",
        files={"file": ("b.pdf", _pdf_bytes("Jeslin\njeslin@example.com\nVAPT Burp"), "application/pdf")},
    )
    assert upload_b.status_code == 201
    resume_b_id = upload_b.json()["id"]

    # Build a minimal evaluation + application for Profile A via confirm path helpers:
    # insert evaluation row through job confirm would need Gemini; create rows directly.
    from app.models.evaluation import ProfileJobEvaluation
    from app.models.job import JobPosting

    job = JobPosting(
        company_name="Example Corp",
        job_title="DevOps Engineer",
        location="Remote",
        required_skills=["AWS"],
        preferred_skills=[],
        employment_type="Full-time",
        job_description="Cloud ops",
        content_hash="acceptance-isolation-hash",
    )
    db.add(job)
    db.flush()
    evaluation = ProfileJobEvaluation(
        profile_id=profile_a["id"],
        job_id=job.id,
        match_score=80.0,
        match_reason="skills",
        matched_skills=["AWS"],
        missing_skills=[],
        eligibility_status="eligible",
        priority_score=80.0,
        evaluation_status="active",
    )
    db.add(evaluation)
    db.commit()
    db.refresh(evaluation)

    application = create_application(db, evaluation_id=evaluation.id)
    assert application.resume_version_id is None

    # Same-profile attach succeeds.
    attached = attach_resume_to_application(db, application.id, resume_a_id)
    assert attached.resume_version_id == resume_a_id

    # Cross-profile attach must fail.
    with pytest.raises(ApplicationServiceError, match="another profile"):
        attach_resume_to_application(db, application.id, resume_b_id)

    db.refresh(application)
    assert application.resume_version_id == resume_a_id


async def test_same_job_can_be_evaluated_by_two_profiles(client: httpx.AsyncClient, db: Session) -> None:
    """Section 12.2 alias covering dual-profile evaluation of one JobPosting."""
    from app.ai.gemini_client import clear_overrides, set_api_key_override, set_client_override
    from app.ai.schemas.job_extraction import FieldEvidence, JobExtraction, ProfileMatch
    from app.models.evaluation import ProfileJobEvaluation
    from app.models.job import JobPosting
    from PIL import Image
    from sqlalchemy import func, select

    clear_overrides()
    set_api_key_override("test-key")

    class _FakeModels:
        def __init__(self, extraction: JobExtraction):
            self._extraction = extraction

        def generate_content(self, **kwargs):  # noqa: ANN003
            del kwargs
            return type("R", (), {"parsed": self._extraction, "text": self._extraction.model_dump_json()})()

    class _FakeClient:
        def __init__(self, extraction: JobExtraction):
            self.models = _FakeModels(extraction)

    image = Image.new("RGB", (32, 24), (1, 2, 3))
    buf = BytesIO()
    image.save(buf, format="PNG")
    png = buf.getvalue()

    extraction = JobExtraction(
        job_title="DevOps Engineer",
        company_name="Example Technologies Pvt Ltd",
        location="Remote",
        experience_required="3+ years",
        required_skills=["AWS", "Kubernetes"],
        preferred_skills=["Terraform"],
        education=None,
        salary_range=None,
        employment_type="Full-time",
        job_description="Operate cloud platforms.",
        recruiter_email=None,
        application_url="https://example.com/jobs/devops",
        posting_date=None,
        extraction_confidence=0.9,
        conflicts_detected=[],
        fields_requiring_review=[],
        field_evidence=[FieldEvidence(field_name="job_title", source_quote="DevOps Engineer")],
        profile_match=ProfileMatch(recommended_profile_id=None, match_score=70, match_reason="skills"),
    )
    set_client_override(_FakeClient(extraction))

    profile_a = await _create_profile(client, "Godson Vincent", "DevOps/Cloud", ["AWS", "Kubernetes"])
    profile_b = await _create_profile(client, "Jeslin Elsa Shaiju", "Cybersecurity/VAPT", ["VAPT"])

    created = await client.post("/api/v1/imports", json={"source_type": "image"})
    import_id = created.json()["id"]
    await client.post(
        f"/api/v1/imports/{import_id}/files",
        files=[("files", ("a.png", png, "image/png"))],
    )
    assert (await client.post(f"/api/v1/imports/{import_id}/extract")).status_code == 200
    reviewed = await client.patch(
        f"/api/v1/imports/{import_id}/review",
        json={
            "job_title": "DevOps Engineer",
            "company_name": "Example Technologies Pvt Ltd",
            "location": "Remote",
            "experience_required": "3+ years",
            "required_skills": ["AWS", "Kubernetes"],
            "preferred_skills": ["Terraform"],
            "education": None,
            "salary_range": None,
            "employment_type": "Full-time",
            "job_description": "Operate cloud platforms.",
            "recruiter_email": None,
            "application_url": "https://example.com/jobs/devops",
            "posting_date": None,
            "selected_profile_id": profile_a["id"],
        },
    )
    assert reviewed.status_code == 200
    confirmed = await client.post(
        f"/api/v1/imports/{import_id}/confirm",
        json={"profile_id": profile_a["id"]},
    )
    assert confirmed.status_code == 200
    job_id = confirmed.json()["job"]["id"]

    evaluated = await client.post(f"/api/v1/jobs/{job_id}/evaluate/{profile_b['id']}")
    assert evaluated.status_code == 200
    assert (db.scalar(select(func.count()).select_from(JobPosting)) or 0) == 1
    assert (db.scalar(select(func.count()).select_from(ProfileJobEvaluation)) or 0) == 2

    clear_overrides()
