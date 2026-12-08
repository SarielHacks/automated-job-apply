"""Upload validation using file signatures, not filename extensions."""

from __future__ import annotations

import re
import zipfile
from io import BytesIO
from pathlib import Path

from app.config import MAX_IMPORT_IMAGE_BYTES, MAX_RESUME_UPLOAD_BYTES

PDF_MAGIC = b"%PDF-"
JPEG_MAGIC = b"\xff\xd8\xff"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
ALLOWED_RESUME_KINDS = frozenset({"pdf", "docx"})
ALLOWED_IMAGE_KINDS = frozenset({"jpg", "jpeg", "png", "webp"})
IMAGE_CONTENT_TYPES = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}


class FileValidationError(ValueError):
    """Raised when an uploaded file fails signature or size checks."""


def sanitize_filename(filename: str | None) -> str:
    raw = Path(filename or "resume").name
    cleaned = re.sub(r"[^\w.\-]+", "_", raw, flags=re.UNICODE).strip("._")
    cleaned = re.sub(r"_+", "_", cleaned)
    return cleaned[:180] or "resume"


def _looks_like_pdf(content: bytes) -> bool:
    return content.startswith(PDF_MAGIC)


def _looks_like_docx(content: bytes) -> bool:
    if len(content) < 4 or content[:2] != b"PK":
        return False
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            names = set(archive.namelist())
    except zipfile.BadZipFile:
        return False
    return "[Content_Types].xml" in names and any(
        name.startswith("word/") for name in names
    )


def _looks_like_jpeg(content: bytes) -> bool:
    return len(content) >= 3 and content.startswith(JPEG_MAGIC)


def _looks_like_png(content: bytes) -> bool:
    return content.startswith(PNG_MAGIC)


def _looks_like_webp(content: bytes) -> bool:
    return (
        len(content) >= 12
        and content[:4] == b"RIFF"
        and content[8:12] == b"WEBP"
    )


def detect_resume_kind(content: bytes) -> str:
    if _looks_like_pdf(content):
        return "pdf"
    if _looks_like_docx(content):
        return "docx"
    raise FileValidationError(
        "Unsupported or corrupted resume file. Only PDF and DOCX uploads are accepted."
    )


def detect_image_kind(content: bytes) -> str:
    if _looks_like_jpeg(content):
        return "jpg"
    if _looks_like_png(content):
        return "png"
    if _looks_like_webp(content):
        return "webp"
    raise FileValidationError(
        "Unsupported or corrupted image. Only JPG, JPEG, PNG, and WEBP uploads are accepted."
    )


def validate_resume_upload(content: bytes, filename: str | None = None) -> tuple[str, str]:
    """Validate bytes and return (kind, sanitized_filename)."""
    if not content:
        raise FileValidationError("Uploaded file is empty.")
    if len(content) > MAX_RESUME_UPLOAD_BYTES:
        raise FileValidationError(
            f"Uploaded file exceeds the {MAX_RESUME_UPLOAD_BYTES // (1024 * 1024)} MB limit."
        )

    kind = detect_resume_kind(content)
    safe_name = sanitize_filename(filename)
    expected_suffix = f".{kind}"
    if not safe_name.lower().endswith(expected_suffix):
        # Preserve the detected type even when the client lied about the extension.
        stem = Path(safe_name).stem or "resume"
        safe_name = f"{stem}{expected_suffix}"
    return kind, safe_name


def validate_image_upload(content: bytes, filename: str | None = None) -> tuple[str, str]:
    """Validate image bytes via magic signatures and return (kind, sanitized_filename)."""
    if not content:
        raise FileValidationError("Uploaded image is empty.")
    if len(content) > MAX_IMPORT_IMAGE_BYTES:
        raise FileValidationError(
            f"Uploaded image exceeds the {MAX_IMPORT_IMAGE_BYTES // (1024 * 1024)} MB limit."
        )

    kind = detect_image_kind(content)
    safe_name = sanitize_filename(filename or f"image.{kind}")
    # Normalize jpeg extension to .jpg for storage consistency.
    storage_ext = "jpg" if kind in {"jpg", "jpeg"} else kind
    if not safe_name.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
        stem = Path(safe_name).stem or "image"
        safe_name = f"{stem}.{storage_ext}"
    elif safe_name.lower().endswith(".jpeg"):
        safe_name = f"{Path(safe_name).stem}.jpg"
    return storage_ext, safe_name
