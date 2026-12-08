"""Resume upload, parsing, isolation, and immutability tests."""

from __future__ import annotations

from io import BytesIO

import fitz
import httpx
from docx import Document


SAMPLE_RESUME_TEXT = """
Godson Vincent
godson@example.com | +91 98765 43210 | Kochi, India
https://github.com/godson

Summary
DevOps engineer with cloud and automation experience.

Skills
Cloud: AWS, GCP, Docker, Kubernetes
Languages: Python, Bash

Experience
DevOps Engineer at Example Corp | Jan 2023 - Present
- Built CI/CD pipelines with GitLab
- Managed Kubernetes clusters

Projects
Job Assistant
- Local-first resume parsing platform

Education
Example University
B.Tech in Computer Science & Engineering | 2019 - 2023

Certifications
AWS Cloud Practitioner - Amazon - 2024

Achievements
- Reduced deployment time by 40%
""".strip()


def _pdf_bytes(text: str = SAMPLE_RESUME_TEXT) -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((50, 50), text)
    payload = document.tobytes()
    document.close()
    return payload


def _docx_bytes(text: str = SAMPLE_RESUME_TEXT) -> bytes:
    document = Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


async def _create_profile(client: httpx.AsyncClient, name: str, profile_name: str) -> dict:
    response = await client.post(
        "/api/v1/profiles",
        json={
            "name": name,
            "profile_name": profile_name,
            "target_roles": ["Engineer"],
            "core_skills": ["Python"],
            "location_preferences": ["Remote"],
        },
    )
    assert response.status_code == 201
    return response.json()


async def test_pdf_resume_can_be_parsed(client: httpx.AsyncClient) -> None:
    profile = await _create_profile(client, "Godson Vincent", "DevOps")
    files = {"file": ("godson.pdf", _pdf_bytes(), "application/pdf")}
    uploaded = await client.post(f"/api/v1/profiles/{profile['id']}/resumes", files=files)
    assert uploaded.status_code == 201
    body = uploaded.json()
    assert body["is_original"] is True
    assert body["version_type"] == "original"
    assert body["structured_data"]["basics"]["email"] == "godson@example.com"

    parsed = await client.post(f"/api/v1/resumes/{body['id']}/parse")
    assert parsed.status_code == 200
    structured = parsed.json()["structured_data"]
    assert structured["basics"]["name"]
    assert any("AWS" in keyword for group in structured["skills"] for keyword in group["keywords"])
    assert structured["work"]


async def test_docx_resume_can_be_parsed(client: httpx.AsyncClient) -> None:
    profile = await _create_profile(client, "Jeslin Elsa Shaiju", "Cybersecurity")
    files = {
        "file": (
            "jeslin.docx",
            _docx_bytes(),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
    }
    uploaded = await client.post(f"/api/v1/profiles/{profile['id']}/resumes", files=files)
    assert uploaded.status_code == 201
    structured = uploaded.json()["structured_data"]
    assert structured["basics"]["email"] == "godson@example.com"
    assert structured["education"]


async def test_unsupported_file_is_rejected(client: httpx.AsyncClient) -> None:
    profile = await _create_profile(client, "Godson Vincent", "DevOps")
    fake_pdf = {"file": ("malware.pdf", b"MZ\x90\x00this-is-not-a-pdf", "application/pdf")}
    rejected = await client.post(f"/api/v1/profiles/{profile['id']}/resumes", files=fake_pdf)
    assert rejected.status_code == 400

    text_as_pdf = {"file": ("notes.pdf", b"just plain text pretending to be pdf", "application/pdf")}
    rejected_text = await client.post(f"/api/v1/profiles/{profile['id']}/resumes", files=text_as_pdf)
    assert rejected_text.status_code == 400


async def test_original_resume_is_immutable(client: httpx.AsyncClient) -> None:
    profile = await _create_profile(client, "Godson Vincent", "DevOps")
    files = {"file": ("godson.pdf", _pdf_bytes(), "application/pdf")}
    uploaded = await client.post(f"/api/v1/profiles/{profile['id']}/resumes", files=files)
    resume = uploaded.json()
    original_path = resume["file_path"]
    before = (await client.get(f"/api/v1/resumes/{resume['id']}/download")).content

    patch = await client.patch(
        f"/api/v1/resumes/{resume['id']}/structured",
        json={
            "structured_data": {
                "basics": {
                    "name": "Godson Vincent",
                    "email": "godson@example.com",
                    "phone": None,
                    "location": "Kochi",
                    "summary": "Updated summary",
                    "links": [],
                },
                "skills": [{"category": "Cloud", "keywords": ["AWS"]}],
                "work": [],
                "projects": [],
                "education": [],
                "certifications": [],
                "achievements": [],
                "parsing_warnings": ["Reviewed manually"],
            }
        },
    )
    assert patch.status_code == 200
    updated = patch.json()
    assert updated["file_path"] == original_path
    assert updated["structured_data"]["basics"]["summary"] == "Updated summary"
    assert updated["is_original"] is True

    after = (await client.get(f"/api/v1/resumes/{resume['id']}/download")).content
    assert after == before


async def test_profile_resume_listing_is_isolated(client: httpx.AsyncClient) -> None:
    profile_a = await _create_profile(client, "Godson Vincent", "DevOps")
    profile_b = await _create_profile(client, "Jeslin Elsa Shaiju", "Cybersecurity")

    upload_a = await client.post(
        f"/api/v1/profiles/{profile_a['id']}/resumes",
        files={"file": ("a.pdf", _pdf_bytes("Godson A\ngodson@example.com\nSkills\nAWS"), "application/pdf")},
    )
    upload_b = await client.post(
        f"/api/v1/profiles/{profile_b['id']}/resumes",
        files={"file": ("b.pdf", _pdf_bytes("Jeslin B\njeslin@example.com\nSkills\nVAPT"), "application/pdf")},
    )
    assert upload_a.status_code == 201
    assert upload_b.status_code == 201

    list_a = await client.get(f"/api/v1/profiles/{profile_a['id']}/resumes")
    list_b = await client.get(f"/api/v1/profiles/{profile_b['id']}/resumes")
    assert list_a.status_code == 200
    assert list_b.status_code == 200
    ids_a = {item["id"] for item in list_a.json()}
    ids_b = {item["id"] for item in list_b.json()}
    assert upload_a.json()["id"] in ids_a
    assert upload_b.json()["id"] not in ids_a
    assert upload_b.json()["id"] in ids_b
    assert upload_a.json()["id"] not in ids_b
