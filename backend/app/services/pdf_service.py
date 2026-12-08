"""Jinja2 HTML resume rendering and Playwright PDF export."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.config import PROJECT_ROOT
from app.schemas.resume import StructuredResumeData
from app.services.resume_service import ResumeServiceError, _windows_long_path, _write_bytes_resilient

TEMPLATE_DIR = PROJECT_ROOT / "data" / "templates" / "resume"
TEMPLATE_NAME = "ats_standard.html"

# Prefer a short browsers path on Windows/OneDrive hosts to avoid MAX_PATH issues.
_DEFAULT_WINDOWS_BROWSERS = Path(r"C:\pw-browsers")
if "PLAYWRIGHT_BROWSERS_PATH" not in os.environ and _DEFAULT_WINDOWS_BROWSERS.exists():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(_DEFAULT_WINDOWS_BROWSERS)


def resolve_template_dir() -> Path:
    override = os.environ.get("RESUME_TEMPLATE_DIR")
    path = Path(override) if override else TEMPLATE_DIR
    if not path.exists():
        raise ResumeServiceError(f"Resume template directory was not found: {path}")
    return path


def _jinja_env() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(resolve_template_dir())),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )


def render_resume_html(structured: StructuredResumeData | dict[str, Any]) -> str:
    data = (
        structured
        if isinstance(structured, StructuredResumeData)
        else StructuredResumeData.model_validate(structured)
    )
    template = _jinja_env().get_template(TEMPLATE_NAME)
    payload = data.model_dump()
    return template.render(
        basics=payload.get("basics") or {},
        skills=payload.get("skills") or [],
        work=payload.get("work") or [],
        projects=payload.get("projects") or [],
        education=payload.get("education") or [],
        certifications=payload.get("certifications") or [],
        achievements=payload.get("achievements") or [],
    )


def html_to_pdf_bytes(html: str) -> bytes:
    """Render HTML to PDF using sync Playwright (thread-safe for FastAPI sync routes)."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover - dependency gate
        raise ResumeServiceError(
            "Playwright is not installed. Run: pip install playwright && playwright install chromium"
        ) from exc

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.set_content(html, wait_until="domcontentloaded")
                pdf_bytes = page.pdf(format="A4", print_background=True, prefer_css_page_size=True)
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001 - surface clean service error
        raise ResumeServiceError(
            "Unable to render PDF with Playwright/Chromium. Ensure Chromium is installed "
            "via `playwright install chromium`."
        ) from exc
    if not pdf_bytes:
        raise ResumeServiceError("Playwright returned an empty PDF.")
    return pdf_bytes


def write_optimized_pdf(absolute_path: Path, structured: StructuredResumeData | dict[str, Any]) -> Path:
    html = render_resume_html(structured)
    pdf_bytes = html_to_pdf_bytes(html)
    absolute_path.parent.mkdir(parents=True, exist_ok=True)
    _write_bytes_resilient(absolute_path, pdf_bytes)
    return _windows_long_path(absolute_path)


def sanitize_download_stem(name: str | None, fallback: str = "Candidate") -> str:
    raw = (name or fallback).strip() or fallback
    cleaned = re.sub(r"[^\w\s-]+", "", raw, flags=re.UNICODE)
    cleaned = re.sub(r"\s+", "_", cleaned).strip("_")
    return cleaned[:80] or fallback


def build_download_filename(resume) -> str:
    """Human-friendly Content-Disposition filename (storage stays short `{id}.ext`)."""
    structured = resume.structured_data or {}
    basics = structured.get("basics") if isinstance(structured, dict) else {}
    candidate = None
    if isinstance(basics, dict):
        candidate = basics.get("name")
    stem = sanitize_download_stem(candidate if isinstance(candidate, str) else None)
    version = getattr(resume, "version_number", 1)
    version_type = getattr(resume, "version_type", "original") or "original"
    suffix = Path(getattr(resume, "file_path", "file.pdf")).suffix.lower() or ".pdf"
    if version_type == "optimized":
        return f"{stem}_Optimized_v{version}{suffix}"
    if version_type == "job_specific":
        return f"{stem}_JobSpecific_v{version}{suffix}"
    return f"{stem}_Original_v{version}{suffix}"
