"""Manual job import foundation tests (Milestone 1D)."""

from __future__ import annotations

from io import BytesIO

import httpx
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.job import JobPosting
from app.models.job_import import JobImport


def _png_bytes(color: tuple[int, int, int] = (30, 144, 255), size: tuple[int, int] = (64, 40)) -> bytes:
    image = Image.new("RGB", size, color)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _jpeg_bytes() -> bytes:
    image = Image.new("RGB", (48, 32), (200, 80, 40))
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


def _webp_bytes() -> bytes:
    image = Image.new("RGB", (48, 32), (40, 180, 90))
    buffer = BytesIO()
    image.save(buffer, format="WEBP", quality=80)
    return buffer.getvalue()


async def test_image_import_creates_job_import(client: httpx.AsyncClient) -> None:
    created = await client.post("/api/v1/imports", json={"source_type": "image"})
    assert created.status_code == 201
    body = created.json()
    assert body["job_id"] is None
    assert body["source_type"] == "image"
    assert body["extraction_status"] == "pending"
    assert body["review_status"] == "unreviewed"
    assert body["image_count"] == 0

    uploaded = await client.post(
        f"/api/v1/imports/{body['id']}/files",
        files=[("files", ("shot.png", _png_bytes(), "image/png"))],
    )
    assert uploaded.status_code == 200
    detail = uploaded.json()
    assert detail["job_id"] is None
    assert detail["image_count"] == 1
    assert detail["artifacts"][0]["kind"] == "png"
    assert detail["original_files_path"]


async def test_multiple_images_attach_to_one_import(client: httpx.AsyncClient) -> None:
    created = await client.post("/api/v1/imports", json={"source_type": "image"})
    import_id = created.json()["id"]

    uploaded = await client.post(
        f"/api/v1/imports/{import_id}/files",
        files=[
            ("files", ("one.png", _png_bytes((10, 20, 30)), "image/png")),
            ("files", ("two.jpg", _jpeg_bytes(), "image/jpeg")),
            ("files", ("three.webp", _webp_bytes(), "image/webp")),
        ],
    )
    assert uploaded.status_code == 200
    body = uploaded.json()
    assert body["image_count"] == 3
    assert len(body["artifacts"]) == 3
    assert [item["index"] for item in body["artifacts"]] == [1, 2, 3]

    again = await client.post(
        f"/api/v1/imports/{import_id}/files",
        files=[("files", ("four.png", _png_bytes((1, 2, 3)), "image/png"))],
    )
    assert again.status_code == 200
    assert again.json()["image_count"] == 4


async def test_clipboard_image_payload_is_supported(client: httpx.AsyncClient) -> None:
    created = await client.post("/api/v1/imports", json={"source_type": "image"})
    import_id = created.json()["id"]

    # Clipboard pastes often arrive as opaque blobs; extension may be missing/wrong.
    uploaded = await client.post(
        f"/api/v1/imports/{import_id}/files",
        data={"source_hint": "clipboard"},
        files=[("files", ("clipboard-image", _png_bytes(), "image/png"))],
    )
    assert uploaded.status_code == 200
    body = uploaded.json()
    assert body["image_count"] == 1
    assert body["artifacts"][0]["source_hint"] == "clipboard"
    assert body["artifacts"][0]["kind"] == "png"


async def test_text_import_creates_job_import(client: httpx.AsyncClient) -> None:
    created = await client.post("/api/v1/imports", json={"source_type": "text"})
    assert created.status_code == 201
    import_id = created.json()["id"]
    assert created.json()["job_id"] is None

    attached = await client.post(
        f"/api/v1/imports/{import_id}/text",
        json={"text": "Senior DevOps Engineer\nCompany: Example\nRequirements: AWS, Kubernetes"},
    )
    assert attached.status_code == 200
    body = attached.json()
    assert body["source_type"] == "text"
    assert body["job_id"] is None
    assert "Kubernetes" in (body["source_text"] or "")


async def test_url_import_creates_job_import(client: httpx.AsyncClient) -> None:
    created = await client.post("/api/v1/imports", json={"source_type": "url"})
    import_id = created.json()["id"]

    rejected = await client.post(
        f"/api/v1/imports/{import_id}/url",
        json={"url": "file:///etc/passwd"},
    )
    assert rejected.status_code in {400, 422}

    attached = await client.post(
        f"/api/v1/imports/{import_id}/url",
        json={"url": "https://boards.greenhouse.io/example/jobs/123"},
    )
    assert attached.status_code == 200
    body = attached.json()
    assert body["source_type"] == "url"
    assert body["source_url"] == "https://boards.greenhouse.io/example/jobs/123"
    assert body["job_id"] is None
    assert body["extraction_status"] == "pending"


async def test_import_original_files_are_preserved(client: httpx.AsyncClient, db: Session) -> None:
    from app.config import resolve_imports_dir

    created = await client.post("/api/v1/imports", json={"source_type": "image"})
    import_id = created.json()["id"]
    original_png = _png_bytes((9, 9, 9))

    uploaded = await client.post(
        f"/api/v1/imports/{import_id}/files",
        files=[("files", ("preserve.png", original_png, "image/png"))],
    )
    assert uploaded.status_code == 200
    artifact = uploaded.json()["artifacts"][0]

    original_path = resolve_imports_dir() / import_id / "originals" / artifact["original_filename"]
    processed_path = resolve_imports_dir() / import_id / "processed" / artifact["processed_filename"]

    assert original_path.exists()
    assert original_path.read_bytes() == original_png
    assert processed_path.exists()
    assert processed_path.read_bytes() != original_png  # derivative differs
    assert processed_path.stat().st_size > 0

    # DB row still has null job_id and pending extraction.
    row = db.get(JobImport, import_id)
    assert row is not None
    assert row.job_id is None
    assert row.extraction_status == "pending"


async def test_abandoned_import_does_not_create_empty_job(client: httpx.AsyncClient, db: Session) -> None:
    created = await client.post("/api/v1/imports", json={"source_type": "image"})
    import_id = created.json()["id"]
    await client.post(
        f"/api/v1/imports/{import_id}/files",
        files=[("files", ("x.png", _png_bytes(), "image/png"))],
    )

    jobs_before = db.scalar(select(func.count()).select_from(JobPosting)) or 0

    abandoned = await client.delete(f"/api/v1/imports/{import_id}")
    assert abandoned.status_code == 200
    body = abandoned.json()
    assert body["review_status"] == "abandoned"
    assert body["job_id"] is None

    jobs_after = db.scalar(select(func.count()).select_from(JobPosting)) or 0
    assert jobs_after == jobs_before

    row = db.get(JobImport, import_id)
    assert row is not None
    assert row.review_status == "abandoned"
    assert row.job_id is None

    # Audit artifacts remain on disk.
    detail = await client.get(f"/api/v1/imports/{import_id}")
    assert detail.status_code == 200
    assert detail.json()["image_count"] == 1


async def test_spoofed_image_extension_is_rejected(client: httpx.AsyncClient) -> None:
    created = await client.post("/api/v1/imports", json={"source_type": "image"})
    import_id = created.json()["id"]
    rejected = await client.post(
        f"/api/v1/imports/{import_id}/files",
        files=[("files", ("evil.png", b"MZ\x90\x00not-an-image", "image/png"))],
    )
    assert rejected.status_code == 400
