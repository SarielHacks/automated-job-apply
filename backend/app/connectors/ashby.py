"""Ashby public job posting connector (Tier 1)."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from app.connectors.base import ConnectorJobPayload
from app.utils.url_security import ManualFallbackRequiredError, UnsafeUrlError, safe_http_get

ASHBY_RE = re.compile(
    r"(?:https?://)?jobs\.ashbyhq\.com/(?P<company>[^/]+)/(?P<job_id>[0-9a-fA-F-]{8,})",
    re.IGNORECASE,
)


class AshbyConnector:
    name = "ashby"

    def matches(self, url: str) -> bool:
        return "ashbyhq.com" in url.lower()

    def fetch(self, url: str) -> ConnectorJobPayload:
        match = ASHBY_RE.search(url)
        if not match:
            # Some Ashby URLs are /company only — not enough for a job payload.
            raise UnsafeUrlError("Unable to parse Ashby company/job id from URL.")
        company = match.group("company")
        job_id = match.group("job_id")
        # Public JSON endpoint used by Ashby hosted boards.
        api_url = f"https://api.ashbyhq.com/posting-api/job-board/{company}?includeCompensation=true"
        response = safe_http_get(api_url)
        if response.status_code in {401, 403, 429}:
            raise ManualFallbackRequiredError(
                f"Ashby API blocked with HTTP {response.status_code}.",
                status_code=response.status_code,
            )
        if response.status_code >= 400:
            raise UnsafeUrlError(f"Ashby API returned HTTP {response.status_code}.")
        payload = response.json()
        jobs = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(jobs, list):
            raise UnsafeUrlError("Unexpected Ashby job board payload.")
        selected = None
        for job in jobs:
            if not isinstance(job, dict):
                continue
            if str(job.get("id")) == job_id or str(job.get("jobUrl", "")).endswith(job_id):
                selected = job
                break
        if selected is None:
            raise UnsafeUrlError("Ashby job id was not found on the public board.")

        description = selected.get("descriptionPlain") or selected.get("descriptionHtml") or ""
        if description:
            description = re.sub(r"<[^>]+>", " ", str(description))
            description = re.sub(r"\s+", " ", description).strip()

        return ConnectorJobPayload(
            source_type="ats",
            source_job_id=f"ashby:{company}:{job_id}",
            canonical_url=selected.get("jobUrl") or url,
            company_name=company.replace("-", " ").title(),
            job_title=selected.get("title"),
            location=selected.get("location"),
            employment_type=selected.get("employmentType"),
            job_description=description,
            application_url=selected.get("jobUrl") or url,
            raw=selected,
        )

