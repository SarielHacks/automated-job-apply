"""Section 12.8 dual-profile end-to-end workflow + restart persistence."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import fitz
import httpx
import pytest
from PIL import Image
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.ai.gemini_client import clear_overrides, set_api_key_override, set_client_override
from app.ai.schemas.job_extraction import FieldEvidence, JobExtraction, ProfileMatch
from app.config import build_database_url
from app.models import (
    CandidateProfile,
    JobImport,
    JobPosting,
    ProfileJobEvaluation,
    ResumeVersion,
)


@pytest.fixture(autouse=True)
def _reset_gemini():
    clear_overrides()
    set_api_key_override("test-key")
    yield
    clear_overrides()


def _png() -> bytes:
    image = Image.new("RGB", (48, 32), (20, 40, 60))
    buf = BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _resume_pdf(name: str, email: str, skills_line: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (40, 40),
        f"{name}\n{email}\nSkills\n{skills_line}\nExperience\nEngineer at Example | 2022 - Present\n- Delivered platform work",
    )
    payload = doc.tobytes()
    doc.close()
    return payload


class _FakeModels:
    def __init__(self, extraction: JobExtraction):
        self._extraction = extraction

    def generate_content(self, **kwargs):  # noqa: ANN003
        del kwargs
        return type("R", (), {"parsed": self._extraction, "text": self._extraction.model_dump_json()})()


class _FakeClient:
    def __init__(self, extraction: JobExtraction):
        self.models = _FakeModels(extraction)


def _devops_extraction(application_url: str) -> JobExtraction:
    return JobExtraction(
        job_title="DevOps Engineer",
        company_name="Example Technologies Pvt Ltd",
        location="Remote",
        experience_required="3+ years",
        required_skills=["AWS", "Kubernetes", "Python"],
        preferred_skills=["Terraform"],
        education=None,
        salary_range=None,
        employment_type="Full-time",
        job_description="Operate cloud platforms and CI/CD.",
        recruiter_email=None,
        application_url=application_url,
        posting_date=None,
        extraction_confidence=0.91,
        conflicts_detected=[],
        fields_requiring_review=[],
        field_evidence=[FieldEvidence(field_name="job_title", source_quote="DevOps Engineer")],
        profile_match=ProfileMatch(recommended_profile_id=None, match_score=82, match_reason="devops skills"),
    )


async def _create_profile(
    client: httpx.AsyncClient,
    name: str,
    profile_name: str,
    skills: list[str],
) -> dict:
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


def _simulate_engine_restart() -> Session:
    """Dispose the live engine and open a fresh Engine/Session against the same SQLite file."""
    from app import database as database_module

    db_path = database_module.DATABASE_PATH
    database_module.engine.dispose()

    fresh_engine = create_engine(
        build_database_url(db_path),
        connect_args={"check_same_thread": False, "timeout": 30},
    )

    @event.listens_for(fresh_engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, connection_record) -> None:  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    fresh_session_factory = sessionmaker(bind=fresh_engine, autoflush=False, expire_on_commit=False)
    database_module.engine = fresh_engine
    database_module.SessionLocal = fresh_session_factory
    return fresh_session_factory()


async def test_end_to_end_dual_profile_workflow_and_restart_persistence(
    client: httpx.AsyncClient,
    db: Session,
) -> None:
    # 1–2. Create Profile A (DevOps/Cloud) & Profile B (Cybersecurity/VAPT)
    profile_a = await _create_profile(
        client,
        "Godson Vincent",
        "DevOps/Cloud",
        ["AWS", "Kubernetes", "Python", "Terraform"],
    )
    profile_b = await _create_profile(
        client,
        "Jeslin Elsa Shaiju",
        "Cybersecurity/VAPT",
        ["VAPT", "Burp Suite", "OWASP"],
    )

    # 3–4. Upload & parse both resumes
    upload_a = await client.post(
        f"/api/v1/profiles/{profile_a['id']}/resumes",
        files={
            "file": (
                "godson.pdf",
                _resume_pdf("Godson Vincent", "godson@example.com", "Cloud: AWS, Kubernetes, Python, Terraform"),
                "application/pdf",
            )
        },
    )
    assert upload_a.status_code == 201
    resume_a = upload_a.json()
    parse_a = await client.post(f"/api/v1/resumes/{resume_a['id']}/parse")
    assert parse_a.status_code == 200
    assert Path(resume_a["file_path"]).exists() or Path(parse_a.json()["file_path"]).exists()

    upload_b = await client.post(
        f"/api/v1/profiles/{profile_b['id']}/resumes",
        files={
            "file": (
                "jeslin.pdf",
                _resume_pdf("Jeslin Elsa Shaiju", "jeslin@example.com", "Security: VAPT, Burp Suite, OWASP"),
                "application/pdf",
            )
        },
    )
    assert upload_b.status_code == 201
    resume_b = upload_b.json()
    parse_b = await client.post(f"/api/v1/resumes/{resume_b['id']}/parse")
    assert parse_b.status_code == 200
    resume_b_path = Path(parse_b.json()["file_path"])
    resume_a_path = Path(parse_a.json()["file_path"])
    assert resume_a_path.exists() and resume_b_path.exists()

    # 5–7. Import DevOps job via screenshot → extract → review → confirm
    set_client_override(
        _FakeClient(_devops_extraction("https://example.com/jobs/devops?utm_source=li&gh_jid=42"))
    )
    created = await client.post("/api/v1/imports", json={"source_type": "image"})
    assert created.status_code == 201
    import_id = created.json()["id"]
    attached = await client.post(
        f"/api/v1/imports/{import_id}/files",
        files=[("files", ("screenshot.png", _png(), "image/png"))],
    )
    assert attached.status_code == 200
    import_files_root = Path(attached.json()["original_files_path"] or "")
    assert import_files_root.exists()

    extracted = await client.post(f"/api/v1/imports/{import_id}/extract")
    assert extracted.status_code == 200
    assert extracted.json()["extraction_status"] == "extracted"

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
            "job_description": "Operate cloud platforms and CI/CD.",
            "recruiter_email": None,
            "application_url": "https://example.com/jobs/devops?utm_source=li&gh_jid=42",
            "posting_date": None,
            "selected_profile_id": profile_a["id"],
        },
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["review_status"] == "reviewed"

    confirmed = await client.post(
        f"/api/v1/imports/{import_id}/confirm",
        json={"profile_id": profile_a["id"]},
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["confirmed"] is True
    job_id = confirmed.json()["job"]["id"]
    evaluation_a_id = confirmed.json()["evaluation"]["id"]

    # 8. Verify 1 canonical JobPosting
    assert (db.scalar(select(func.count()).select_from(JobPosting)) or 0) == 1

    # 9–10. Evaluate against both profiles → 2 ProfileJobEvaluation rows
    evaluated_b = await client.post(f"/api/v1/jobs/{job_id}/evaluate/{profile_b['id']}")
    assert evaluated_b.status_code == 200
    assert (db.scalar(select(func.count()).select_from(ProfileJobEvaluation)) or 0) == 2
    evaluation_b_id = evaluated_b.json()["id"]
    assert evaluation_b_id != evaluation_a_id

    # 11–13. Re-import same job via URL → reuse existing JobPosting (zero duplicates)
    set_client_override(
        _FakeClient(_devops_extraction("https://example.com/jobs/devops?utm_campaign=repost"))
    )
    url_import = await client.post("/api/v1/imports", json={"source_type": "url"})
    url_import_id = url_import.json()["id"]
    await client.post(
        f"/api/v1/imports/{url_import_id}/url",
        json={"url": "https://example.com/jobs/devops?utm_campaign=repost"},
    )
    # Bypass live network: seed extraction via text path with same payload
    await client.post(
        f"/api/v1/imports/{url_import_id}/text",
        json={"text": "DevOps Engineer at Example Technologies Pvt Ltd — AWS Kubernetes Python"},
    )
    text_extracted = await client.post(f"/api/v1/imports/{url_import_id}/extract-text")
    assert text_extracted.status_code == 200
    await client.patch(
        f"/api/v1/imports/{url_import_id}/review",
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
            "job_description": "Operate cloud platforms and CI/CD.",
            "recruiter_email": None,
            "application_url": "https://example.com/jobs/devops?utm_campaign=repost",
            "posting_date": None,
            "selected_profile_id": profile_a["id"],
        },
    )
    reused = await client.post(
        f"/api/v1/imports/{url_import_id}/confirm",
        json={"profile_id": profile_a["id"], "force_create_new": False},
    )
    assert reused.status_code == 200
    # Either auto-confirmed against existing or returned duplicate warning with existing_job
    body = reused.json()
    if body.get("confirmed"):
        assert body["job"]["id"] == job_id
    else:
        assert body.get("duplicate_detected") is True
        assert body["existing_job"]["id"] == job_id
        # Explicitly reuse
        reused = await client.post(
            f"/api/v1/imports/{url_import_id}/confirm",
            json={"profile_id": profile_a["id"], "use_existing_job_id": job_id},
        )
        assert reused.status_code == 200
        assert reused.json()["job"]["id"] == job_id

    assert (db.scalar(select(func.count()).select_from(JobPosting)) or 0) == 1

    # 14–15. Generate job-specific resume for Profile A; Profile B untouched
    tailored = await client.post(f"/api/v1/evaluations/{evaluation_a_id}/tailor-resume")
    assert tailored.status_code == 200
    tailored_resume = tailored.json()["resume"]
    assert tailored_resume["version_type"] == "job_specific"
    assert tailored_resume["source_job_id"] == job_id
    assert tailored_resume["profile_id"] == profile_a["id"]
    tailored_path = Path(tailored_resume["file_path"])
    assert tailored_path.exists()

    list_b = await client.get(f"/api/v1/profiles/{profile_b['id']}/resumes")
    assert list_b.status_code == 200
    b_versions = list_b.json()
    assert len(b_versions) == 1
    assert b_versions[0]["id"] == resume_b["id"]
    assert all(item["version_type"] != "job_specific" for item in b_versions)

    # Capture IDs/paths before simulated restart
    profile_a_id = profile_a["id"]
    profile_b_id = profile_b["id"]
    resume_a_id = resume_a["id"]
    resume_b_id = resume_b["id"]
    tailored_id = tailored_resume["id"]
    paths_to_keep = [resume_a_path, resume_b_path, tailored_path, import_files_root]

    # 16–19. Simulate full DB/app session teardown & fresh engine restart
    db.close()
    fresh_db = _simulate_engine_restart()
    try:
        assert fresh_db.scalar(text("SELECT 1")) == 1
        assert (fresh_db.scalar(select(func.count()).select_from(CandidateProfile)) or 0) == 2
        assert (fresh_db.scalar(select(func.count()).select_from(JobPosting)) or 0) == 1
        assert (fresh_db.scalar(select(func.count()).select_from(ProfileJobEvaluation)) or 0) == 2
        assert fresh_db.get(CandidateProfile, profile_a_id) is not None
        assert fresh_db.get(CandidateProfile, profile_b_id) is not None
        assert fresh_db.get(JobPosting, job_id) is not None
        assert fresh_db.get(ProfileJobEvaluation, evaluation_a_id) is not None
        assert fresh_db.get(ProfileJobEvaluation, evaluation_b_id) is not None
        assert fresh_db.get(ResumeVersion, resume_a_id) is not None
        assert fresh_db.get(ResumeVersion, resume_b_id) is not None
        tailored_row = fresh_db.get(ResumeVersion, tailored_id)
        assert tailored_row is not None
        assert tailored_row.profile_id == profile_a_id
        assert tailored_row.source_job_id == job_id
        assert (fresh_db.scalar(select(func.count()).select_from(JobImport)) or 0) >= 2

        for path in paths_to_keep:
            assert path.exists(), f"Expected persisted artifact missing: {path}"
    finally:
        fresh_db.close()
