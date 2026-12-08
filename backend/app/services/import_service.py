"""Manual job import foundation: create, attach artifacts, abandon (no JobPosting)."""

from __future__ import annotations

import json
import os
import time
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import (
    MAX_IMPORT_PROCESSED_TOTAL_BYTES,
    PROJECT_ROOT,
    resolve_imports_dir,
)
from app.models.base import new_uuid
from app.models.job_import import JobImport
from app.schemas.job_import import ImportArtifactRead, JobImportRead
from app.utils.file_validation import (
    IMAGE_CONTENT_TYPES,
    FileValidationError,
    validate_image_upload,
)

META_FILENAME = "import_meta.json"
ALLOWED_SOURCE_TYPES = frozenset({"image", "url", "text"})


class ImportNotFoundError(LookupError):
    pass


class ImportServiceError(ValueError):
    pass


def _windows_long_path(path: Path) -> Path:
    resolved = path if path.is_absolute() else path.resolve()
    text = str(resolved)
    if os.name == "nt" and not text.startswith("\\\\?\\"):
        return Path("\\\\?\\" + text)
    return resolved


def _write_bytes_resilient(path: Path, content: bytes, *, attempts: int = 5) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    target_str = str(_windows_long_path(path))
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            with open(target_str, "wb") as handle:
                handle.write(content)
            return
        except FileNotFoundError as exc:
            last_error = exc
            path.parent.mkdir(parents=True, exist_ok=True)
            time.sleep(0.15 * (attempt + 1))
    assert last_error is not None
    raise last_error


def _store_relative_path(absolute: Path) -> str:
    try:
        return absolute.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
    except ValueError:
        return absolute.resolve().as_posix()


def _import_root(import_id: str) -> Path:
    return resolve_imports_dir() / import_id


def _meta_path(import_id: str) -> Path:
    return _import_root(import_id) / META_FILENAME


def _empty_meta() -> dict[str, Any]:
    return {
        "source_text": None,
        "files": [],
        "user_corrections": None,
        "extraction_error": None,
    }


def _read_meta(import_id: str) -> dict[str, Any]:
    path = _meta_path(import_id)
    if not path.exists():
        return _empty_meta()
    try:
        payload = json.loads(_windows_long_path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _empty_meta()
    if not isinstance(payload, dict):
        return _empty_meta()
    files = payload.get("files")
    if not isinstance(files, list):
        files = []
    corrections = payload.get("user_corrections")
    if corrections is not None and not isinstance(corrections, dict):
        corrections = None
    error = payload.get("extraction_error")
    if error is not None and not isinstance(error, str):
        error = str(error)
    return {
        "source_text": payload.get("source_text") if isinstance(payload.get("source_text"), str) else None,
        "files": files,
        "user_corrections": corrections,
        "extraction_error": error,
    }


def _write_meta(import_id: str, meta: dict[str, Any]) -> None:
    path = _meta_path(import_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(meta, indent=2, ensure_ascii=False).encode("utf-8")
    _write_bytes_resilient(path, content)


def _ensure_import_dirs(import_id: str) -> tuple[Path, Path, Path]:
    root = _import_root(import_id)
    originals = root / "originals"
    processed = root / "processed"
    for path in (resolve_imports_dir(), root, originals, processed):
        path.mkdir(parents=True, exist_ok=True)
    return root, originals, processed


def get_import(db: Session, import_id: str) -> JobImport:
    job_import = db.get(JobImport, import_id)
    if job_import is None:
        raise ImportNotFoundError(f"Import '{import_id}' was not found.")
    return job_import


def _artifact_reads(meta: dict[str, Any]) -> list[ImportArtifactRead]:
    artifacts: list[ImportArtifactRead] = []
    for item in meta.get("files") or []:
        if not isinstance(item, dict):
            continue
        try:
            artifacts.append(ImportArtifactRead.model_validate(item))
        except Exception:  # noqa: BLE001 - skip corrupt meta rows
            continue
    return artifacts


def to_import_read(job_import: JobImport) -> JobImportRead:
    meta = _read_meta(job_import.id)
    artifacts = _artifact_reads(meta)
    processed_total = sum(item.processed_bytes for item in artifacts)
    return JobImportRead(
        id=job_import.id,
        job_id=job_import.job_id,
        source_type=job_import.source_type,
        source_url=job_import.source_url,
        original_files_path=job_import.original_files_path,
        extraction_result=job_import.extraction_result,
        extraction_status=job_import.extraction_status,
        review_status=job_import.review_status,
        profile_recommendation=job_import.profile_recommendation,
        created_at=job_import.created_at,
        confirmed_at=job_import.confirmed_at,
        source_text=meta.get("source_text"),
        artifacts=artifacts,
        image_count=len(artifacts),
        processed_total_bytes=processed_total,
        user_corrections=meta.get("user_corrections"),
        extraction_error=meta.get("extraction_error"),
    )


def create_import(db: Session, source_type: str) -> JobImport:
    if source_type not in ALLOWED_SOURCE_TYPES:
        raise ImportServiceError("source_type must be one of: image, url, text.")

    import_id = new_uuid()
    root, originals, _processed = _ensure_import_dirs(import_id)
    _write_meta(import_id, _empty_meta())

    job_import = JobImport(
        id=import_id,
        job_id=None,
        source_type=source_type,
        source_url=None,
        original_files_path=_store_relative_path(originals),
        extraction_result=None,
        extraction_status="pending",
        review_status="unreviewed",
        profile_recommendation=None,
        confirmed_at=None,
    )
    db.add(job_import)
    db.commit()
    db.refresh(job_import)

    if job_import.job_id is not None:
        raise ImportServiceError("JobImport.job_id must remain null until confirmation.")
    # Touch root so relative path resolution is stable on Windows/OneDrive.
    root.mkdir(parents=True, exist_ok=True)
    return job_import


def list_imports(db: Session) -> list[JobImport]:
    statement = select(JobImport).order_by(JobImport.created_at.desc())
    return list(db.scalars(statement).all())


def _compress_derivative(content: bytes, kind: str) -> tuple[bytes, str]:
    """
    Create a compressed derivative under the 20 MB total payload safeguard.

    Prefer WEBP; fall back to JPEG. Never alters the original bytes on disk.
    """
    try:
        with Image.open(BytesIO(content)) as image:
            image.load()
            if image.mode not in ("RGB", "L"):
                image = image.convert("RGB")
            elif image.mode == "L":
                image = image.convert("RGB")

            max_edge = 1600
            width, height = image.size
            scale = min(1.0, max_edge / max(width, height))
            if scale < 1.0:
                image = image.resize(
                    (max(1, int(width * scale)), max(1, int(height * scale))),
                    Image.Resampling.LANCZOS,
                )

            buffer = BytesIO()
            image.save(buffer, format="WEBP", quality=72, method=4)
            payload = buffer.getvalue()
            if payload:
                return payload, "webp"

            buffer = BytesIO()
            image.save(buffer, format="JPEG", quality=75, optimize=True)
            return buffer.getvalue(), "jpg"
    except Exception as exc:  # noqa: BLE001
        raise ImportServiceError("Unable to process image derivative with Pillow.") from exc


def attach_images(
    db: Session,
    import_id: str,
    files: list[tuple[str | None, bytes, str | None]],
) -> JobImport:
    """
    Attach one or more images to an import.

    `files` items are (filename, content, source_hint) where source_hint may be
    'clipboard' or 'upload' for audit/UI purposes.
    """
    job_import = get_import(db, import_id)
    if job_import.review_status == "abandoned":
        raise ImportServiceError("Cannot attach files to an abandoned import.")
    if not files:
        raise ImportServiceError("At least one image file is required.")

    _root, originals_dir, processed_dir = _ensure_import_dirs(import_id)
    meta = _read_meta(import_id)
    existing_files: list[dict[str, Any]] = list(meta.get("files") or [])
    next_index = len(existing_files) + 1
    current_processed_total = sum(int(item.get("processed_bytes") or 0) for item in existing_files)

    new_entries: list[dict[str, Any]] = []
    for filename, content, source_hint in files:
        try:
            kind, _safe = validate_image_upload(content, filename)
        except FileValidationError as exc:
            raise ImportServiceError(str(exc)) from exc

        short_id = uuid4().hex[:8]
        original_name = f"{next_index:02d}_{short_id}.{kind}"
        original_path = originals_dir / original_name
        _write_bytes_resilient(original_path, content)

        derivative_bytes, derivative_kind = _compress_derivative(content, kind)
        processed_name = f"{next_index:02d}_{short_id}.{derivative_kind}"
        processed_path = processed_dir / processed_name

        projected_total = current_processed_total + len(derivative_bytes)
        if projected_total > MAX_IMPORT_PROCESSED_TOTAL_BYTES:
            # Re-compress more aggressively once before failing.
            try:
                with Image.open(BytesIO(content)) as image:
                    image.load()
                    image = image.convert("RGB")
                    image.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
                    buffer = BytesIO()
                    image.save(buffer, format="WEBP", quality=55, method=4)
                    derivative_bytes = buffer.getvalue()
                    derivative_kind = "webp"
                    processed_name = f"{next_index:02d}_{short_id}.{derivative_kind}"
                    processed_path = processed_dir / processed_name
            except Exception as exc:  # noqa: BLE001
                raise ImportServiceError(
                    "Processed image payload would exceed the 20 MB safeguard."
                ) from exc
            projected_total = current_processed_total + len(derivative_bytes)
            if projected_total > MAX_IMPORT_PROCESSED_TOTAL_BYTES:
                raise ImportServiceError(
                    "Processed image payload would exceed the 20 MB safeguard."
                )

        _write_bytes_resilient(processed_path, derivative_bytes)
        entry = {
            "index": next_index,
            "short_id": short_id,
            "kind": kind,
            "content_type": IMAGE_CONTENT_TYPES.get(kind, "application/octet-stream"),
            "original_filename": original_name,
            "original_relpath": _store_relative_path(original_path),
            "processed_filename": processed_name,
            "processed_relpath": _store_relative_path(processed_path),
            "original_bytes": len(content),
            "processed_bytes": len(derivative_bytes),
            "source_hint": source_hint,
        }
        new_entries.append(entry)
        current_processed_total = projected_total
        next_index += 1

    meta["files"] = existing_files + new_entries
    _write_meta(import_id, meta)

    job_import.original_files_path = _store_relative_path(originals_dir)
    # Keep extraction_result null until Milestone 1E Gemini extraction.
    if job_import.extraction_status != "pending":
        job_import.extraction_status = "pending"
    db.commit()
    db.refresh(job_import)
    return job_import


def attach_text(db: Session, import_id: str, text: str) -> JobImport:
    job_import = get_import(db, import_id)
    if job_import.review_status == "abandoned":
        raise ImportServiceError("Cannot attach text to an abandoned import.")
    cleaned = text.strip()
    if not cleaned:
        raise ImportServiceError("Pasted text cannot be empty.")

    _ensure_import_dirs(import_id)
    meta = _read_meta(import_id)
    meta["source_text"] = cleaned
    _write_meta(import_id, meta)

    # Also persist a plain-text audit copy beside originals/processed.
    text_path = _import_root(import_id) / "source_text.txt"
    _write_bytes_resilient(text_path, cleaned.encode("utf-8"))

    if job_import.source_type != "text" and job_import.source_type != "image":
        # Preserve declared source_type; text attach is allowed as supplemental.
        pass
    db.commit()
    db.refresh(job_import)
    return job_import


def attach_url(db: Session, import_id: str, url: str) -> JobImport:
    job_import = get_import(db, import_id)
    if job_import.review_status == "abandoned":
        raise ImportServiceError("Cannot attach a URL to an abandoned import.")
    cleaned = url.strip()
    lowered = cleaned.lower()
    if not (lowered.startswith("http://") or lowered.startswith("https://")):
        raise ImportServiceError("Only http and https URLs are accepted.")

    _ensure_import_dirs(import_id)
    job_import.source_url = cleaned
    db.commit()
    db.refresh(job_import)
    return job_import


def abandon_import(db: Session, import_id: str) -> JobImport:
    """
    Cancel/archive an import.

    Sets review_status='abandoned', preserves audit artifacts, and never creates
    a JobPosting row. job_id remains null unless it was already confirmed earlier.
    """
    from app.models.job import JobPosting

    job_import = get_import(db, import_id)
    before_job_id = job_import.job_id
    job_count_before = db.scalar(select(JobPosting.id).limit(1))
    job_import.review_status = "abandoned"
    # Do not invent a job_id on abandon.
    if job_import.job_id is None:
        pass
    db.commit()
    db.refresh(job_import)

    if job_import.job_id != before_job_id:
        raise ImportServiceError("Abandoning an import must not alter job_id.")
    # Soft check: abandoning must not require a JobPosting to exist.
    _ = job_count_before
    return job_import


def _active_profile_summaries(db: Session) -> list[dict[str, Any]]:
    from app.models.profile import CandidateProfile

    rows = list(
        db.scalars(select(CandidateProfile).where(CandidateProfile.is_active.is_(True))).all()
    )
    return [
        {
            "id": row.id,
            "name": row.name,
            "profile_name": row.profile_name,
            "target_roles": list(row.target_roles or []),
            "core_skills": list(row.core_skills or []),
        }
        for row in rows
    ]


def _validate_profile_recommendation(
    db: Session,
    extraction: Any,
) -> dict[str, Any] | None:
    """Nullify recommended_profile_id when it is missing/inactive; never trust raw model IDs."""
    from app.models.profile import CandidateProfile

    match = getattr(extraction, "profile_match", None)
    if match is None:
        return None

    payload = match.model_dump() if hasattr(match, "model_dump") else dict(match)
    recommended = payload.get("recommended_profile_id")
    if recommended:
        profile = db.get(CandidateProfile, recommended)
        if profile is None or not profile.is_active:
            payload["recommended_profile_id"] = None
            payload["match_reason"] = (
                f"{payload.get('match_reason') or ''} "
                "(recommended_profile_id rejected: unknown or inactive profile)"
            ).strip()
            payload["validation_rejected"] = True
        else:
            payload["validation_rejected"] = False
    else:
        payload["validation_rejected"] = False
    return payload


def _persist_extraction_success(
    db: Session,
    job_import: JobImport,
    extraction: Any,
) -> JobImport:
    from app.ai.schemas.job_extraction import JobExtraction

    if not isinstance(extraction, JobExtraction):
        extraction = JobExtraction.model_validate(extraction)

    recommendation = _validate_profile_recommendation(db, extraction)
    # Preserve raw extraction; keep validated recommendation separately.
    raw = extraction.model_dump()
    if recommendation is not None and raw.get("profile_match") is not None:
        raw["profile_match"] = {
            **raw["profile_match"],
            "recommended_profile_id": recommendation.get("recommended_profile_id"),
        }

    job_import.extraction_result = raw
    job_import.profile_recommendation = recommendation
    job_import.extraction_status = "extracted"
    # Never create JobPosting during extraction (1F owns confirm/dedupe).
    job_import.job_id = job_import.job_id  # unchanged; remains null for unconfirmed imports

    meta = _read_meta(job_import.id)
    meta["extraction_error"] = None
    _write_meta(job_import.id, meta)

    audit_path = _import_root(job_import.id) / "extraction.json"
    _write_bytes_resilient(
        audit_path,
        json.dumps(
            {
                "extraction_result": raw,
                "profile_recommendation": recommendation,
            },
            indent=2,
            ensure_ascii=False,
        ).encode("utf-8"),
    )

    db.commit()
    db.refresh(job_import)
    return job_import


def _persist_extraction_failure(db: Session, job_import: JobImport, error: str) -> JobImport:
    job_import.extraction_status = "failed"
    # Do not wipe a prior successful extraction_result if re-extract fails; only mark failed.
    meta = _read_meta(job_import.id)
    meta["extraction_error"] = error
    _write_meta(job_import.id, meta)
    db.commit()
    db.refresh(job_import)
    return job_import


def _load_processed_images(import_id: str) -> list[tuple[bytes, str]]:
    meta = _read_meta(import_id)
    images: list[tuple[bytes, str]] = []
    for item in meta.get("files") or []:
        if not isinstance(item, dict):
            continue
        filename = item.get("processed_filename")
        if not filename:
            continue
        path = _import_root(import_id) / "processed" / str(filename)
        if not path.exists():
            continue
        content = _windows_long_path(path).read_bytes()
        kind = str(filename).rsplit(".", 1)[-1].lower()
        mime = {
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
            "png": "image/png",
            "webp": "image/webp",
        }.get(kind, "application/octet-stream")
        images.append((content, mime))
    return images


def _strip_html_to_text(html: str) -> str:
    import re

    text = html or ""
    text = re.sub(r"(?is)<(script|style|nav|footer|header)[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?is)<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:50_000]


def _playwright_fetch_page_text(url: str) -> str:
    """Tier 2: headless Playwright render with SSRF-validated URL."""
    from app.utils.url_security import validate_url_safety

    validate_url_safety(url)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover
        raise ImportServiceError("Playwright is not installed for Tier-2 URL rendering.") from exc

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=20000)
                # Semantic content wait — networkidle optional only.
                for selector in ("main", "article", "[role='main']", "body"):
                    try:
                        page.wait_for_selector(selector, timeout=3000)
                        break
                    except Exception:  # noqa: BLE001
                        continue
                html = page.content()
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001
        raise ImportServiceError(f"Playwright URL rendering failed: {exc}") from exc
    return _strip_html_to_text(html)


def extract_images(db: Session, import_id: str) -> JobImport:
    from app.ai.gemini_client import GeminiClientError, extract_from_images

    job_import = get_import(db, import_id)
    if job_import.review_status == "abandoned":
        raise ImportServiceError("Cannot extract an abandoned import.")
    images = _load_processed_images(import_id)
    if not images:
        raise ImportServiceError("No processed images are attached to this import.")

    profiles = _active_profile_summaries(db)
    try:
        extraction = extract_from_images(images, profiles)
        return _persist_extraction_success(db, job_import, extraction)
    except GeminiClientError as exc:
        _persist_extraction_failure(db, job_import, str(exc))
        raise ImportServiceError(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        _persist_extraction_failure(db, job_import, str(exc))
        raise ImportServiceError(f"Extraction failed: {exc}") from exc


def extract_text(db: Session, import_id: str) -> JobImport:
    from app.ai.gemini_client import GeminiClientError, extract_from_text

    job_import = get_import(db, import_id)
    if job_import.review_status == "abandoned":
        raise ImportServiceError("Cannot extract an abandoned import.")
    meta = _read_meta(import_id)
    text = meta.get("source_text")
    if not text:
        raise ImportServiceError("No pasted text is attached to this import.")

    profiles = _active_profile_summaries(db)
    try:
        extraction = extract_from_text(str(text), profiles)
        return _persist_extraction_success(db, job_import, extraction)
    except GeminiClientError as exc:
        _persist_extraction_failure(db, job_import, str(exc))
        raise ImportServiceError(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        _persist_extraction_failure(db, job_import, str(exc))
        raise ImportServiceError(f"Extraction failed: {exc}") from exc


def extract_url(db: Session, import_id: str) -> JobImport:
    """
    Three-tier URL extraction:
      Tier 1 ATS connectors → Tier 2 Playwright → Tier 3 manual fallback status.
    """
    from app.ai.gemini_client import GeminiClientError, extract_from_url_text
    from app.ai.schemas.job_extraction import JobExtraction
    from app.connectors import detect_connector
    from app.utils.url_security import (
        ManualFallbackRequiredError,
        UnsafeUrlError,
        UrlFetchTimeoutError,
        safe_http_get,
        validate_url_safety,
    )

    job_import = get_import(db, import_id)
    if job_import.review_status == "abandoned":
        raise ImportServiceError("Cannot extract an abandoned import.")
    if not job_import.source_url:
        raise ImportServiceError("No source URL is attached to this import.")

    profiles = _active_profile_summaries(db)
    url = job_import.source_url
    meta = _read_meta(import_id)

    try:
        validate_url_safety(url)
        connector = detect_connector(url)
        if connector is not None:
            # Tier 1 — known ATS public APIs
            payload = connector.fetch(url)
            extraction = JobExtraction.model_validate(payload.to_extraction_dict())
            # Attach connector metadata into raw extraction for confirm/dedupe.
            raw = extraction.model_dump()
            raw["source_job_id"] = payload.source_job_id
            raw["canonical_url"] = payload.canonical_url
            raw["application_url"] = payload.application_url or raw.get("application_url")
            extraction = JobExtraction.model_validate(
                {k: v for k, v in raw.items() if k in JobExtraction.model_fields}
            )
            # Persist extended metadata alongside schema fields.
            persisted = _persist_extraction_success(db, job_import, extraction)
            result = dict(persisted.extraction_result or {})
            result["source_job_id"] = payload.source_job_id
            result["canonical_url"] = payload.canonical_url
            result["ingestion_tier"] = "ats_connector"
            result["connector"] = connector.name
            persisted.extraction_result = result
            db.commit()
            db.refresh(persisted)
            return persisted

        # Tier 2 — SSRF-safe GET first; on HTML pages use Playwright render.
        response = safe_http_get(url)
        if response.status_code in {401, 403, 429}:
            raise ManualFallbackRequiredError(
                f"URL fetch blocked with HTTP {response.status_code}.",
                status_code=response.status_code,
            )
        content_type = (response.headers.get("content-type") or "").lower()
        if "html" in content_type or not response.text.strip():
            page_text = _playwright_fetch_page_text(url)
        else:
            page_text = _strip_html_to_text(response.text)
        if not page_text.strip():
            raise ManualFallbackRequiredError("No extractable page text. Use screenshot or paste text.")

        extraction = extract_from_url_text(url, page_text, profiles)
        persisted = _persist_extraction_success(db, job_import, extraction)
        result = dict(persisted.extraction_result or {})
        result["canonical_url"] = url
        result["ingestion_tier"] = "playwright"
        persisted.extraction_result = result
        db.commit()
        db.refresh(persisted)
        return persisted
    except ManualFallbackRequiredError as exc:
        meta["manual_fallback_required"] = True
        meta["manual_fallback_reason"] = exc.reason
        meta["extraction_error"] = exc.reason
        _write_meta(import_id, meta)
        job_import.extraction_status = "failed"
        db.commit()
        db.refresh(job_import)
        raise ImportServiceError(
            f"manual_fallback_required: {exc.reason}"
        ) from exc
    except UrlFetchTimeoutError as exc:
        _persist_extraction_failure(db, job_import, str(exc))
        raise ImportServiceError(str(exc)) from exc
    except UnsafeUrlError as exc:
        _persist_extraction_failure(db, job_import, str(exc))
        raise ImportServiceError(str(exc)) from exc
    except GeminiClientError as exc:
        _persist_extraction_failure(db, job_import, str(exc))
        raise ImportServiceError(str(exc)) from exc
    except ImportServiceError as exc:
        _persist_extraction_failure(db, job_import, str(exc))
        raise
    except Exception as exc:  # noqa: BLE001
        _persist_extraction_failure(db, job_import, str(exc))
        raise ImportServiceError(f"Extraction failed: {exc}") from exc


def save_review(db: Session, import_id: str, payload: Any) -> JobImport:
    """
    Save user-corrected fields and selected profile.

    Preserves original extraction_result audit history; stores corrections separately.
    Does not create JobPosting rows (deferred to Milestone 1F confirm/dedupe).
    """
    from app.models.job import JobPosting
    from app.models.profile import CandidateProfile
    from app.schemas.job_import import JobImportReviewUpdate

    job_import = get_import(db, import_id)
    if job_import.review_status == "abandoned":
        raise ImportServiceError("Cannot review an abandoned import.")
    if not job_import.extraction_result:
        raise ImportServiceError("Run extraction before saving review corrections.")

    review = (
        payload
        if isinstance(payload, JobImportReviewUpdate)
        else JobImportReviewUpdate.model_validate(payload)
    )

    if review.selected_profile_id:
        profile = db.get(CandidateProfile, review.selected_profile_id)
        if profile is None or not profile.is_active:
            raise ImportServiceError("selected_profile_id must reference an active candidate profile.")

    corrections = review.model_dump()
    meta = _read_meta(import_id)
    meta["user_corrections"] = corrections
    _write_meta(import_id, meta)

    before_job_id = job_import.job_id
    job_import.review_status = "reviewed"
    db.commit()
    db.refresh(job_import)

    # Review alone never creates or links JobPosting rows (confirm does).
    if job_import.job_id != before_job_id:
        raise ImportServiceError("Review must not alter job_id.")
    _ = JobPosting
    return job_import


def _resolved_job_fields(job_import: JobImport) -> dict[str, Any]:
    """Merge extraction_result with user_corrections for confirm."""
    base = dict(job_import.extraction_result or {})
    meta = _read_meta(job_import.id)
    corrections = meta.get("user_corrections") or {}
    if isinstance(corrections, dict):
        for key, value in corrections.items():
            if key == "selected_profile_id":
                continue
            base[key] = value
    if not base.get("canonical_url"):
        base["canonical_url"] = base.get("application_url") or job_import.source_url
    return base


def confirm_import(
    db: Session,
    import_id: str,
    *,
    force_create_new: bool = False,
    use_existing_job_id: str | None = None,
    profile_id: str | None = None,
) -> dict[str, Any]:
    """
    Transactional confirm: link/create JobPosting + ProfileJobEvaluation.

    When a duplicate is found and neither force_create_new nor use_existing_job_id
    is provided, returns structured duplicate warning metadata (no DB mutation).
    """
    from app.models.base import utcnow
    from app.models.profile import CandidateProfile
    from app.services import duplicate_service, evaluation_service, job_service

    job_import = get_import(db, import_id)
    if job_import.review_status == "abandoned":
        raise ImportServiceError("Cannot confirm an abandoned import.")
    if not job_import.extraction_result and not _read_meta(import_id).get("user_corrections"):
        raise ImportServiceError("Import has no extraction/review data to confirm.")

    meta = _read_meta(import_id)
    corrections = meta.get("user_corrections") or {}
    selected_profile_id = profile_id or (
        corrections.get("selected_profile_id") if isinstance(corrections, dict) else None
    )
    if not selected_profile_id:
        selected_profile_id = (job_import.profile_recommendation or {}).get("recommended_profile_id")
    if not selected_profile_id:
        raise ImportServiceError("selected_profile_id is required to confirm an import.")
    profile = db.get(CandidateProfile, selected_profile_id)
    if profile is None or not profile.is_active:
        raise ImportServiceError("selected_profile_id must reference an active candidate profile.")

    fields = _resolved_job_fields(job_import)
    company = fields.get("company_name") or "Unknown Company"
    title = fields.get("job_title") or "Unknown Role"

    if use_existing_job_id:
        job = job_service.get_job(db, use_existing_job_id)
    else:
        match = None
        if not force_create_new:
            match = duplicate_service.find_global_duplicate(
                db,
                company_name=company,
                job_title=title,
                location=fields.get("location"),
                canonical_url=fields.get("canonical_url") or fields.get("application_url"),
                source_job_id=fields.get("source_job_id"),
            )
        if match is not None and not force_create_new:
            profile_state = duplicate_service.find_profile_duplicate_state(
                db, profile_id=selected_profile_id, job_id=match.job.id
            )
            warning = duplicate_service.duplicate_warning_payload(match, profile_state)
            warning["import_id"] = import_id
            warning["selected_profile_id"] = selected_profile_id
            warning["confirmed"] = False
            return warning

        raw_applicants = fields.get("applicant_count")
        applicant_count = raw_applicants if isinstance(raw_applicants, int) else None
        job = job_service.create_job_posting(
            db,
            company_name=company,
            job_title=title,
            location=fields.get("location"),
            experience_required=fields.get("experience_required"),
            required_skills=list(fields.get("required_skills") or []),
            preferred_skills=list(fields.get("preferred_skills") or []),
            education=fields.get("education"),
            salary_range=fields.get("salary_range"),
            employment_type=fields.get("employment_type"),
            job_description=fields.get("job_description"),
            recruiter_email=fields.get("recruiter_email"),
            posting_date=fields.get("posting_date"),
            canonical_url=fields.get("canonical_url") or fields.get("application_url"),
            source_job_id=fields.get("source_job_id"),
            applicant_count=applicant_count,
            applicant_count_is_estimate=True,
        )

    evaluation, created = evaluation_service.create_or_get_evaluation(
        db, profile_id=selected_profile_id, job_id=job.id
    )
    profile_state = duplicate_service.find_profile_duplicate_state(
        db, profile_id=selected_profile_id, job_id=job.id
    )

    job_import.job_id = job.id
    job_import.review_status = "confirmed"
    job_import.confirmed_at = utcnow()
    db.commit()
    db.refresh(job_import)

    return {
        "confirmed": True,
        "duplicate_detected": False,
        "import": to_import_read(job_import).model_dump(mode="json"),
        "job": {
            "id": job.id,
            "company_name": job.company_name,
            "job_title": job.job_title,
            "location": job.location,
            "canonical_url": job.canonical_url,
            "source_job_id": job.source_job_id,
        },
        "evaluation": {
            "id": evaluation.id,
            "profile_id": evaluation.profile_id,
            "job_id": evaluation.job_id,
            "match_score": evaluation.match_score,
            "match_reason": evaluation.match_reason,
            "matched_skills": evaluation.matched_skills,
            "missing_skills": evaluation.missing_skills,
            "eligibility_status": evaluation.eligibility_status,
            "priority_score": evaluation.priority_score,
            "priority_tier": evaluation.priority_tier,
            "priority_breakdown": evaluation.priority_breakdown,
            "created": created,
        },
        "existing_application": (
            {
                "id": profile_state.application.id,
                "application_status": profile_state.application.application_status,
            }
            if profile_state.application
            else None
        ),
    }

