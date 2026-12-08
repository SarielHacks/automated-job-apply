"""Content hashing helpers for canonical job postings."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def job_content_hash(
    *,
    company_name: str,
    job_title: str,
    location: str | None = None,
    canonical_url: str | None = None,
    source_job_id: str | None = None,
    required_skills: list[str] | None = None,
    job_description: str | None = None,
) -> str:
    payload: dict[str, Any] = {
        "company_name": (company_name or "").strip().lower(),
        "job_title": (job_title or "").strip().lower(),
        "location": (location or "").strip().lower(),
        "canonical_url": (canonical_url or "").strip().lower(),
        "source_job_id": (source_job_id or "").strip().lower(),
        "required_skills": sorted((s or "").strip().lower() for s in (required_skills or []) if s),
        "job_description": (job_description or "").strip().lower()[:2000],
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
