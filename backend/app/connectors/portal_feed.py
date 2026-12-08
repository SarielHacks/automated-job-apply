"""Public career portal JSON / RSS / XML feed connector (Milestone 2B)."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from typing import Any
from urllib.parse import urlparse

from app.connectors.base import DiscoveredJob, infer_work_mode, strip_html
from app.utils.url_security import ManualFallbackRequiredError, UnsafeUrlError, safe_http_get


def _local(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[-1]
    return tag


def _text(node: ET.Element | None) -> str | None:
    if node is None or node.text is None:
        return None
    return strip_html(node.text)


def _find_child(parent: ET.Element, *names: str) -> ET.Element | None:
    wanted = {name.lower() for name in names}
    for child in list(parent):
        if _local(child.tag).lower() in wanted:
            return child
    return None


def _parse_rss_xml(content: str, feed_url: str) -> list[DiscoveredJob]:
    root = ET.fromstring(content)
    items: list[ET.Element] = []
    for node in root.iter():
        if _local(node.tag).lower() in {"item", "entry"}:
            items.append(node)

    host = urlparse(feed_url).hostname or "portal"
    company_default = host.replace("www.", "").split(".")[0].replace("-", " ").title()
    discovered: list[DiscoveredJob] = []
    for index, item in enumerate(items):
        title = _text(_find_child(item, "title"))
        link_node = _find_child(item, "link", "id")
        link = None
        if link_node is not None:
            link = (link_node.get("href") or link_node.text or "").strip() or None
        description = _text(_find_child(item, "description", "summary", "content"))
        location = _text(_find_child(item, "location", "region"))
        pub_date = _text(_find_child(item, "pubDate", "published", "updated"))
        if not title:
            continue
        guid = _text(_find_child(item, "guid", "id")) or link or f"{feed_url}#{index}"
        discovered.append(
            DiscoveredJob(
                source_job_id=f"portal:{guid}"[:255],
                canonical_url=link,
                company_name=company_default,
                job_title=title,
                location=location,
                work_mode=infer_work_mode(location, description),
                job_description=description,
                posting_date=pub_date,
                raw_payload={"title": title, "link": link, "description": description},
            )
        )
    return discovered


def _parse_json_jobs(payload: Any, feed_url: str) -> list[DiscoveredJob]:
    host = urlparse(feed_url).hostname or "portal"
    company_default = host.replace("www.", "").split(".")[0].replace("-", " ").title()

    if isinstance(payload, dict):
        for key in ("jobs", "items", "results", "data", "postings"):
            if isinstance(payload.get(key), list):
                payload = payload[key]
                break
    if not isinstance(payload, list):
        raise UnsafeUrlError("Portal feed JSON did not contain a job list.")

    discovered: list[DiscoveredJob] = []
    for index, item in enumerate(payload):
        if not isinstance(item, dict):
            continue
        title = item.get("title") or item.get("job_title") or item.get("name")
        if not title:
            continue
        company = item.get("company") or item.get("company_name") or company_default
        location = item.get("location") or item.get("city")
        description = strip_html(
            item.get("description") or item.get("job_description") or item.get("summary")
        )
        url = item.get("url") or item.get("canonical_url") or item.get("link") or item.get("apply_url")
        source_id = item.get("id") or item.get("source_job_id") or url or f"{feed_url}#{index}"
        work_mode = item.get("work_mode") or item.get("workplace") or infer_work_mode(
            location if isinstance(location, str) else None,
            description,
            str(item.get("employment_type") or ""),
        )
        discovered.append(
            DiscoveredJob(
                source_job_id=f"portal:{source_id}"[:255],
                canonical_url=url if isinstance(url, str) else None,
                company_name=str(company),
                job_title=str(title),
                location=location if isinstance(location, str) else None,
                work_mode=work_mode if isinstance(work_mode, str) else None,
                experience_required=(
                    str(item["experience_required"]) if item.get("experience_required") else None
                ),
                required_skills=[str(s) for s in (item.get("required_skills") or []) if s],
                preferred_skills=[str(s) for s in (item.get("preferred_skills") or []) if s],
                job_description=description,
                posting_date=str(item.get("posting_date") or item.get("published_at") or "") or None,
                applicant_count=item.get("applicant_count")
                if isinstance(item.get("applicant_count"), int)
                else None,
                employment_type=str(item["employment_type"]) if item.get("employment_type") else None,
                raw_payload=item,
            )
        )
    return discovered


def list_portal_feed_jobs(feed_url: str) -> list[DiscoveredJob]:
    """
    Fetch a public JSON/RSS/XML career feed with SSRF validation.

    Partial parse failures raise UnsafeUrlError; callers may treat empty lists
    as soft failures when appropriate.
    """
    response = safe_http_get(feed_url)
    if response.status_code in {401, 403, 429}:
        raise ManualFallbackRequiredError(
            f"Portal feed blocked with HTTP {response.status_code}.",
            status_code=response.status_code,
        )
    if response.status_code >= 400:
        raise UnsafeUrlError(f"Portal feed returned HTTP {response.status_code}.")

    content_type = (response.headers.get("content-type") or "").lower()
    text = response.text or ""
    stripped = text.lstrip()

    if "json" in content_type or stripped.startswith("{") or stripped.startswith("["):
        try:
            payload = response.json()
        except json.JSONDecodeError as exc:
            raise UnsafeUrlError("Portal feed claimed JSON but could not be parsed.") from exc
        return _parse_json_jobs(payload, feed_url)

    if (
        "xml" in content_type
        or "rss" in content_type
        or "atom" in content_type
        or stripped.startswith("<?xml")
        or stripped.startswith("<rss")
        or stripped.startswith("<feed")
    ):
        try:
            return _parse_rss_xml(text, feed_url)
        except ET.ParseError as exc:
            raise UnsafeUrlError("Portal feed XML/RSS could not be parsed.") from exc

    # Last resort: try JSON then XML.
    try:
        return _parse_json_jobs(json.loads(text), feed_url)
    except (json.JSONDecodeError, UnsafeUrlError):
        pass
    try:
        return _parse_rss_xml(text, feed_url)
    except ET.ParseError as exc:
        raise UnsafeUrlError("Unsupported portal feed format.") from exc


class PortalFeedConnector:
    name = "portal_feed"

    def list_feed(self, feed_url: str) -> list[DiscoveredJob]:
        return list_portal_feed_jobs(feed_url)
