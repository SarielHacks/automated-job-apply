"""Greenhouse public board connector (Tier 1 single-job + board listing)."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, urlparse

from app.connectors.base import ConnectorJobPayload, DiscoveredJob, infer_work_mode, strip_html
from app.utils.url_security import ManualFallbackRequiredError, UnsafeUrlError, safe_http_get

GREENHOUSE_BOARD_RE = re.compile(
    r"(?:https?://)?(?:boards(?:\.eu)?\.greenhouse\.io|job-boards\.greenhouse\.io)/(?P<board>[^/]+)/jobs/(?P<job_id>\d+)",
    re.IGNORECASE,
)


def _board_api_url(board_token: str) -> str:
    token = board_token.strip().strip("/")
    return f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"


def _http_get_json(url: str) -> Any:
    response = safe_http_get(url)
    if response.status_code in {401, 403, 429}:
        raise ManualFallbackRequiredError(
            f"Greenhouse API blocked with HTTP {response.status_code}.",
            status_code=response.status_code,
        )
    if response.status_code >= 400:
        raise UnsafeUrlError(f"Greenhouse API returned HTTP {response.status_code}.")
    return response.json()


def list_greenhouse_board_jobs(board_token: str) -> list[DiscoveredJob]:
    """Fetch all public Greenhouse board listings (SSRF-validated)."""
    data = _http_get_json(_board_api_url(board_token))
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        raise UnsafeUrlError("Unexpected Greenhouse board payload.")

    company = board_token.replace("-", " ").title()
    discovered: list[DiscoveredJob] = []
    for item in jobs:
        if not isinstance(item, dict):
            continue
        job_id = item.get("id")
        title = item.get("title")
        if not job_id or not title:
            continue
        location = None
        if isinstance(item.get("location"), dict):
            location = item["location"].get("name")
        elif isinstance(item.get("location"), str):
            location = item.get("location")
        description = strip_html(item.get("content") or item.get("description"))
        absolute_url = item.get("absolute_url")
        discovered.append(
            DiscoveredJob(
                source_job_id=f"greenhouse:{board_token}:{job_id}",
                canonical_url=absolute_url,
                company_name=company,
                job_title=str(title),
                location=location,
                work_mode=infer_work_mode(location, description),
                job_description=description,
                posting_date=str(item.get("updated_at") or item.get("created_at") or "") or None,
                raw_payload=item,
            )
        )
    return discovered


class GreenhouseConnector:
    name = "greenhouse"

    def matches(self, url: str) -> bool:
        return bool(GREENHOUSE_BOARD_RE.search(url) or "greenhouse.io" in url.lower())

    def fetch(self, url: str) -> ConnectorJobPayload:
        match = GREENHOUSE_BOARD_RE.search(url)
        board = None
        job_id = None
        if match:
            board = match.group("board")
            job_id = match.group("job_id")
        else:
            parsed = urlparse(url)
            qs = parse_qs(parsed.query)
            board = (qs.get("for") or qs.get("token") or [None])[0]
            job_id = (qs.get("gh_jid") or qs.get("token") or [None])[0]
            if job_id and not str(job_id).isdigit():
                job_id = None
            path_match = re.search(r"/jobs/(\d+)", parsed.path)
            if path_match:
                job_id = path_match.group(1)
            if not board:
                parts = [p for p in parsed.path.split("/") if p]
                if parts:
                    board = parts[0]

        if not board or not job_id:
            raise UnsafeUrlError("Unable to parse Greenhouse board/job id from URL.")

        api_url = f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}"
        data = _http_get_json(api_url)
        location = None
        if isinstance(data.get("location"), dict):
            location = data["location"].get("name")
        elif isinstance(data.get("location"), str):
            location = data.get("location")

        description = strip_html(data.get("content") or data.get("description"))

        return ConnectorJobPayload(
            source_type="ats",
            source_job_id=f"greenhouse:{board}:{job_id}",
            canonical_url=data.get("absolute_url") or url,
            company_name=board.replace("-", " ").title(),
            job_title=data.get("title"),
            location=location,
            job_description=description,
            application_url=data.get("absolute_url") or url,
            raw=data if isinstance(data, dict) else {},
        )

    def list_board(self, board_token: str) -> list[DiscoveredJob]:
        return list_greenhouse_board_jobs(board_token)
