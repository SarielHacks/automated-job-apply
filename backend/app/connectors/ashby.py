"""Ashby public job posting connector (Tier 1 single-job + board listing)."""

from __future__ import annotations

import re
from typing import Any

from app.connectors.base import ConnectorJobPayload, DiscoveredJob, infer_work_mode, strip_html
from app.utils.url_security import ManualFallbackRequiredError, UnsafeUrlError, safe_http_get

ASHBY_RE = re.compile(
    r"(?:https?://)?jobs\.ashbyhq\.com/(?P<company>[^/]+)/(?P<job_id>[0-9a-fA-F-]{8,})",
    re.IGNORECASE,
)


def _board_api_url(board_name: str) -> str:
    name = board_name.strip().strip("/")
    return f"https://api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true"


def _http_get_json(url: str) -> Any:
    response = safe_http_get(url)
    if response.status_code in {401, 403, 429}:
        raise ManualFallbackRequiredError(
            f"Ashby API blocked with HTTP {response.status_code}.",
            status_code=response.status_code,
        )
    if response.status_code >= 400:
        raise UnsafeUrlError(f"Ashby API returned HTTP {response.status_code}.")
    return response.json()


def list_ashby_board_jobs(board_name: str) -> list[DiscoveredJob]:
    """Fetch all public Ashby board listings (SSRF-validated)."""
    payload = _http_get_json(_board_api_url(board_name))
    jobs = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(jobs, list):
        raise UnsafeUrlError("Unexpected Ashby job board payload.")

    company = board_name.replace("-", " ").title()
    discovered: list[DiscoveredJob] = []
    for item in jobs:
        if not isinstance(item, dict):
            continue
        job_id = item.get("id")
        title = item.get("title")
        if not job_id or not title:
            continue
        description = strip_html(item.get("descriptionPlain") or item.get("descriptionHtml"))
        location = item.get("location")
        employment_type = item.get("employmentType")
        workplace = item.get("workplaceType") or item.get("isRemote")
        workplace_text = "remote" if workplace is True else str(workplace or "")
        discovered.append(
            DiscoveredJob(
                source_job_id=f"ashby:{board_name}:{job_id}",
                canonical_url=item.get("jobUrl"),
                company_name=company,
                job_title=str(title),
                location=location if isinstance(location, str) else None,
                work_mode=infer_work_mode(
                    location if isinstance(location, str) else None,
                    workplace_text,
                    employment_type,
                    description,
                ),
                employment_type=employment_type if isinstance(employment_type, str) else None,
                job_description=description,
                posting_date=str(item.get("publishedAt") or item.get("updatedAt") or "") or None,
                raw_payload=item,
            )
        )
    return discovered


class AshbyConnector:
    name = "ashby"

    def matches(self, url: str) -> bool:
        return "ashbyhq.com" in url.lower()

    def fetch(self, url: str) -> ConnectorJobPayload:
        match = ASHBY_RE.search(url)
        if not match:
            raise UnsafeUrlError("Unable to parse Ashby company/job id from URL.")
        company = match.group("company")
        job_id = match.group("job_id")
        payload = _http_get_json(_board_api_url(company))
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

        description = strip_html(selected.get("descriptionPlain") or selected.get("descriptionHtml"))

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

    def list_board(self, board_name: str) -> list[DiscoveredJob]:
        return list_ashby_board_jobs(board_name)
