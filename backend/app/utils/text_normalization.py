"""Text and URL normalisation helpers for duplicate detection."""

from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

TRACKING_PARAM_PREFIXES = ("utm_",)
TRACKING_PARAM_EXACT = frozenset(
    {
        "refid",
        "fbclid",
        "gclid",
        "trk",
        "mc_cid",
        "mc_eid",
        "igshid",
        "si",
        "spm",
        "ref",
        "source",
        "campaign",
    }
)
JOB_IDENTIFYING_PARAMS = frozenset(
    {
        "gh_jid",
        "jobid",
        "job_id",
        "id",
        "lever-origin",
    }
)

COMPANY_SUFFIX_RE = re.compile(
    r"\b(private\s+limited|pvt\.?\s*ltd\.?|pvt\.?|ltd\.?|limited|inc\.?|incorporated|"
    r"corp\.?|corporation|technologies|technology|tech|llc|llp|co\.?|company)\b",
    re.IGNORECASE,
)
WHITESPACE_RE = re.compile(r"\s+")


def normalize_company_name(name: str | None) -> str:
    """Normalise company names without erasing the core brand token."""
    if not name:
        return ""
    text = name.strip().lower()
    text = COMPANY_SUFFIX_RE.sub(" ", text)
    text = re.sub(r"[^\w\s&+-]+", " ", text)
    text = WHITESPACE_RE.sub(" ", text).strip()
    return text


def normalize_job_title(title: str | None) -> str:
    if not title:
        return ""
    text = title.strip().lower()
    text = re.sub(r"[^\w\s/+#-]+", " ", text)
    return WHITESPACE_RE.sub(" ", text).strip()


def fuzzy_match_key(company_name: str | None, job_title: str | None) -> str:
    return f"{normalize_company_name(company_name)}::{normalize_job_title(job_title)}".strip(":")


def canonicalize_url(url: str | None) -> str | None:
    """
    Strip tracking query params while preserving job-identifying IDs.

    Returns None for empty input.
    """
    if not url or not str(url).strip():
        return None
    parsed = urlparse(str(url).strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return str(url).strip()

    kept: list[tuple[str, str]] = []
    for key, value in parse_qsl(parsed.query, keep_blank_values=True):
        lowered = key.lower()
        if lowered.startswith(TRACKING_PARAM_PREFIXES):
            continue
        if lowered in TRACKING_PARAM_EXACT and lowered not in JOB_IDENTIFYING_PARAMS:
            continue
        kept.append((key, value))

    query = urlencode(kept, doseq=True)
    path = parsed.path.rstrip("/") or "/"
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            path,
            "",
            query,
            "",  # drop fragment
        )
    )
