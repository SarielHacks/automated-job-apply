"""Lever public postings connector (Tier 1 single-job + board listing)."""

from __future__ import annotations

import re
from typing import Any

from app.connectors.base import ConnectorJobPayload, DiscoveredJob, infer_work_mode, strip_html
from app.utils.url_security import ManualFallbackRequiredError, UnsafeUrlError, safe_http_get

LEVER_RE = re.compile(
    r"(?:https?://)?jobs\.lever\.co/(?P<company>[^/]+)/(?P<job_id>[0-9a-fA-F-]{8,})",
    re.IGNORECASE,
)


def _board_api_url(company_slug: str) -> str:
    slug = company_slug.strip().strip("/")
    return f"https://api.lever.co/v0/postings/{slug}?mode=json"


def _http_get_json(url: str) -> Any:
    response = safe_http_get(url)
    if response.status_code in {401, 403, 429}:
        raise ManualFallbackRequiredError(
            f"Lever API blocked with HTTP {response.status_code}.",
            status_code=response.status_code,
        )
    if response.status_code >= 400:
        raise UnsafeUrlError(f"Lever API returned HTTP {response.status_code}.")
    return response.json()


def _skills_from_lists(lists: Any) -> list[str]:
    skills: list[str] = []
    if not isinstance(lists, list):
        return skills
    for block in lists:
        text = block.get("text") if isinstance(block, dict) else None
        if text:
            skills.extend([part.strip() for part in re.split(r"[,;/]", text) if part.strip()][:12])
    return skills


def list_lever_board_jobs(company_slug: str) -> list[DiscoveredJob]:
    """Fetch all public Lever board listings (SSRF-validated)."""
    data = _http_get_json(_board_api_url(company_slug))
    if not isinstance(data, list):
        raise UnsafeUrlError("Unexpected Lever board payload.")

    company = company_slug.replace("-", " ").title()
    discovered: list[DiscoveredJob] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        job_id = item.get("id")
        title = item.get("text") or item.get("title")
        if not job_id or not title:
            continue
        categories = item.get("categories") or {}
        location = categories.get("location") if isinstance(categories, dict) else None
        commitment = categories.get("commitment") if isinstance(categories, dict) else None
        workplace = categories.get("workplaceType") if isinstance(categories, dict) else None
        description = strip_html(item.get("descriptionPlain") or item.get("description"))
        discovered.append(
            DiscoveredJob(
                source_job_id=f"lever:{company_slug}:{job_id}",
                canonical_url=item.get("hostedUrl") or item.get("applyUrl"),
                company_name=company,
                job_title=str(title),
                location=location,
                work_mode=infer_work_mode(location, workplace, commitment, description),
                employment_type=commitment,
                required_skills=_skills_from_lists(item.get("lists")),
                job_description=description,
                posting_date=str(item.get("createdAt")) if item.get("createdAt") is not None else None,
                raw_payload=item,
            )
        )
    return discovered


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
        data = _http_get_json(api_url)
        categories = data.get("categories") or {}
        description = strip_html(data.get("descriptionPlain") or data.get("description"))

        return ConnectorJobPayload(
            source_type="ats",
            source_job_id=f"lever:{company}:{job_id}",
            canonical_url=data.get("hostedUrl") or data.get("applyUrl") or url,
            company_name=company.replace("-", " ").title(),
            job_title=data.get("text") or data.get("title"),
            location=categories.get("location") if isinstance(categories, dict) else None,
            employment_type=categories.get("commitment") if isinstance(categories, dict) else None,
            required_skills=_skills_from_lists(data.get("lists")),
            job_description=description,
            application_url=data.get("applyUrl") or data.get("hostedUrl") or url,
            posting_date=str(data.get("createdAt")) if data.get("createdAt") is not None else None,
            raw=data if isinstance(data, dict) else {},
        )

    def list_board(self, company_slug: str) -> list[DiscoveredJob]:
        return list_lever_board_jobs(company_slug)
