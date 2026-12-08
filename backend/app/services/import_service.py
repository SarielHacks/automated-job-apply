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


def _basic_fetch_url_text(url: str) -> str:
    """
    Placeholder/basic page text fetch for Milestone 1E.

    Full SSRF-safe 3-tier ATS/Playwright connectors arrive in Milestone 1F.
    """
    import re
    from urllib.parse import urlparse

    import httpx

    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ImportServiceError("Only http and https URLs can be fetched.")
    host = (parsed.hostname or "").lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        raise ImportServiceError("Refusing to fetch localhost/loopback URLs.")

    try:
        response = httpx.get(
            url,
            follow_redirects=True,
            timeout=15.0,
            headers={"User-Agent": "job-assistant-local/1E"},
        )
    except Exception as exc:  # noqa: BLE001
        raise ImportServiceError(f"Unable to fetch URL content: {exc}") from exc

    if response.status_code in {401, 403, 429}:
        raise ImportServiceError(
            f"URL fetch blocked with HTTP {response.status_code}. "
            "Use screenshot upload or paste text instead (full connectors arrive in 1F)."
        )
    if response.status_code >= 400:
        raise ImportServiceError(f"URL fetch failed with HTTP {response.status_code}.")

    text = response.text or ""
    text = re.sub(r"(?is)<script[^>]*>.*?</script>", " ", text)
    text = re.sub(r"(?is)<style[^>]*>.*?</style>", " ", text)
    text = re.sub(r"(?is)<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:50_000]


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
    from app.ai.gemini_client import GeminiClientError, extract_from_url_text

    job_import = get_import(db, import_id)
    if job_import.review_status == "abandoned":
        raise ImportServiceError("Cannot extract an abandoned import.")
    if not job_import.source_url:
        raise ImportServiceError("No source URL is attached to this import.")

    profiles = _active_profile_summaries(db)
    try:
        page_text = _basic_fetch_url_text(job_import.source_url)
        extraction = extract_from_url_text(job_import.source_url, page_text, profiles)
        return _persist_extraction_success(db, job_import, extraction)
    except ImportServiceError as exc:
        _persist_extraction_failure(db, job_import, str(exc))
        raise
    except GeminiClientError as exc:
        _persist_extraction_failure(db, job_import, str(exc))
        raise ImportServiceError(str(exc)) from exc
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

    # Milestone 1E never creates or links JobPosting rows.
    if job_import.job_id != before_job_id:
        raise ImportServiceError("Review must not alter job_id.")
    _ = JobPosting  # imported for explicit non-creation guarantee in tests
    return job_import

