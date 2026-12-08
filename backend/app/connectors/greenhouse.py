"""Greenhouse public board connector (Tier 1)."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

from app.connectors.base import ConnectorJobPayload
from app.utils.url_security import ManualFallbackRequiredError, UnsafeUrlError, safe_http_get

GREENHOUSE_BOARD_RE = re.compile(
    r"(?:https?://)?(?:boards(?:\.eu)?\.greenhouse\.io|job-boards\.greenhouse\.io)/(?P<board>[^/]+)/jobs/(?P<job_id>\d+)",
    re.IGNORECASE,
)
GREENHOUSE_EMBED_RE = re.compile(
    r"(?:https?://)?boards(?:\.eu)?\.greenhouse\.io/embed/job_app\?.*(?:for|token)=(?P<board>[^&]+).*?(?:token|gh_jid)=(?P<job_id>\d+)",
    re.IGNORECASE,
)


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
                # token query may be board slug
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
        response = safe_http_get(api_url)
        if response.status_code in {401, 403, 429}:
            raise ManualFallbackRequiredError(
                f"Greenhouse API blocked with HTTP {response.status_code}.",
                status_code=response.status_code,
            )
        if response.status_code >= 400:
            raise UnsafeUrlError(f"Greenhouse API returned HTTP {response.status_code}.")
        data = response.json()
        location = None
        if isinstance(data.get("location"), dict):
            location = data["location"].get("name")
        elif isinstance(data.get("location"), str):
            location = data.get("location")

        description = data.get("content") or data.get("description")
        if isinstance(description, str):
            # Greenhouse content is often HTML.
            description = re.sub(r"<[^>]+>", " ", description)
            description = re.sub(r"\s+", " ", description).strip()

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
