"""Lever public postings connector (Tier 1)."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from app.connectors.base import ConnectorJobPayload
from app.utils.url_security import ManualFallbackRequiredError, UnsafeUrlError, safe_http_get

LEVER_RE = re.compile(
    r"(?:https?://)?jobs\.lever\.co/(?P<company>[^/]+)/(?P<job_id>[0-9a-fA-F-]{8,})",
    re.IGNORECASE,
)


class LeverConnector:
    name = "lever"

    def matches(self, url: str) -> bool:
        return "jobs.lever.co" in url.lower()

    def fetch(self, url: str) -> ConnectorJobPayload:
        match = LEVER_RE.search(url)
        if not match:
            raise UnsafeUrlError("Unable to parse Lever company/job id from URL.")
        company = match.group("company")
        job_id = match.group("job_id")
        api_url = f"https://api.lever.co/v0/postings/{company}/{job_id}"
        response = safe_http_get(api_url)
        if response.status_code in {401, 403, 429}:
            raise ManualFallbackRequiredError(
                f"Lever API blocked with HTTP {response.status_code}.",
                status_code=response.status_code,
            )
        if response.status_code >= 400:
            raise UnsafeUrlError(f"Lever API returned HTTP {response.status_code}.")
        data = response.json()
        categories = data.get("categories") or {}
        description = data.get("descriptionPlain") or data.get("description") or ""
        if description:
            description = re.sub(r"<[^>]+>", " ", str(description))
            description = re.sub(r"\s+", " ", description).strip()
        lists = data.get("lists") or []
        skills: list[str] = []
        for block in lists:
            text = block.get("text") if isinstance(block, dict) else None
            if text:
                skills.extend([part.strip() for part in re.split(r"[,;/]", text) if part.strip()][:12])

        return ConnectorJobPayload(
            source_type="ats",
            source_job_id=f"lever:{company}:{job_id}",
            canonical_url=data.get("hostedUrl") or data.get("applyUrl") or url,
            company_name=company.replace("-", " ").title(),
            job_title=data.get("text") or data.get("title"),
            location=categories.get("location") if isinstance(categories, dict) else None,
            employment_type=categories.get("commitment") if isinstance(categories, dict) else None,
            required_skills=skills,
            job_description=description,
            application_url=data.get("applyUrl") or data.get("hostedUrl") or url,
            posting_date=str(data.get("createdAt")) if data.get("createdAt") is not None else None,
            raw=data if isinstance(data, dict) else {},
        )
