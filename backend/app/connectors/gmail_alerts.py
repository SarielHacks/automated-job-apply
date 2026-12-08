"""Gmail job-alert ingestion connector (Milestone 2C).

Anti-bot rules:
- Public ATS links (Greenhouse/Lever/Ashby) are resolved via SSRF-safe connectors.
- Auth-walled portals (LinkedIn/Naukri/etc.) are parsed from the email card/snippet
  with Gemini — never scraped behind login walls.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import re
from email import message_from_bytes
from email.message import Message
from typing import Any, Optional
from urllib.parse import urlparse

from bs4 import BeautifulSoup
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import resolve_gmail_alert_query
from app.connectors.base import DiscoveredJob, infer_work_mode, strip_html
from app.models.job_import import JobImport
from app.services.gmail_oauth_service import GmailOAuthError, get_credentials
from app.utils.url_security import ManualFallbackRequiredError, UnsafeUrlError

logger = logging.getLogger(__name__)

AUTH_WALLED_HOST_FRAGMENTS = (
    "linkedin.com",
    "naukri.com",
    "indeed.com",
    "glassdoor.com",
    "ziprecruiter.com",
    "monster.com",
)

PUBLIC_ATS_HOST_FRAGMENTS = (
    "greenhouse.io",
    "lever.co",
    "ashbyhq.com",
)

DEFAULT_MAX_MESSAGES = 25

_gmail_list_override = None


def set_gmail_list_override(fn) -> None:  # noqa: ANN001
    """Test hook replacing Gmail API list/parse pipeline."""
    global _gmail_list_override
    _gmail_list_override = fn


def clear_gmail_list_override() -> None:
    set_gmail_list_override(None)


def gmail_message_source_url(message_id: str) -> str:
    return f"gmail:{message_id}"


def is_gmail_message_processed(db: Session, message_id: str) -> bool:
    marker = gmail_message_source_url(message_id)
    count = db.scalar(select(func.count()).select_from(JobImport).where(JobImport.source_url == marker)) or 0
    return int(count) > 0


def _decode_body(payload: dict[str, Any]) -> tuple[str, str]:
    """Return (text, html) from a Gmail API message payload."""
    text_parts: list[str] = []
    html_parts: list[str] = []

    def walk(part: dict[str, Any]) -> None:
        mime = (part.get("mimeType") or "").lower()
        body = part.get("body") or {}
        data = body.get("data")
        if data:
            try:
                decoded = base64.urlsafe_b64decode(data.encode("utf-8")).decode("utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                decoded = ""
            if mime == "text/plain":
                text_parts.append(decoded)
            elif mime == "text/html":
                html_parts.append(decoded)
        for child in part.get("parts") or []:
            if isinstance(child, dict):
                walk(child)

    walk(payload)
    return "\n".join(text_parts).strip(), "\n".join(html_parts).strip()


def _extract_links(html: str, text: str) -> list[str]:
    links: list[str] = []
    if html:
        soup = BeautifulSoup(html, "html.parser")
        for anchor in soup.find_all("a", href=True):
            href = str(anchor.get("href") or "").strip()
            if href.startswith("http://") or href.startswith("https://"):
                links.append(href)
    if text:
        links.extend(re.findall(r"https?://[^\s<>\")]+", text))
    # Deduplicate preserving order
    seen: set[str] = set()
    ordered: list[str] = []
    for link in links:
        cleaned = link.rstrip(").,]}>\"'")
        if cleaned not in seen:
            seen.add(cleaned)
            ordered.append(cleaned)
    return ordered


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return ""


def is_auth_walled_url(url: str) -> bool:
    host = _host(url)
    return any(fragment in host for fragment in AUTH_WALLED_HOST_FRAGMENTS)


def is_public_ats_url(url: str) -> bool:
    host = _host(url)
    return any(fragment in host for fragment in PUBLIC_ATS_HOST_FRAGMENTS)


def _card_snippets_from_html(html: str) -> list[str]:
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    cards: list[str] = []
    # Common alert structures: table rows / list items / nested divs with job links.
    candidates = soup.select("tr, li, div, table")
    for node in candidates:
        text = " ".join(node.stripped_strings)
        if len(text) < 40:
            continue
        lower = text.lower()
        if not any(token in lower for token in ("apply", "job", "role", "engineer", "developer", "analyst")):
            continue
        links = [a.get("href") for a in node.find_all("a", href=True)]
        if not links and "http" not in text:
            continue
        cards.append(text[:4000])
    # Fallback: whole document text chunks
    if not cards:
        full = " ".join(soup.stripped_strings)
        if full:
            cards.append(full[:6000])
    # Cap to avoid runaway Gemini calls
    return cards[:8]


def _discovered_from_connector_payload(payload: Any, *, message_id: str, index: int) -> DiscoveredJob | None:
    title = getattr(payload, "job_title", None)
    company = getattr(payload, "company_name", None)
    if not title or not company:
        return None
    return DiscoveredJob(
        source_job_id=getattr(payload, "source_job_id", None) or f"gmail:{message_id}:{index}",
        canonical_url=getattr(payload, "canonical_url", None) or getattr(payload, "application_url", None),
        company_name=str(company),
        job_title=str(title),
        location=getattr(payload, "location", None),
        work_mode=infer_work_mode(getattr(payload, "location", None), getattr(payload, "job_description", None)),
        experience_required=getattr(payload, "experience_required", None),
        required_skills=list(getattr(payload, "required_skills", None) or []),
        preferred_skills=list(getattr(payload, "preferred_skills", None) or []),
        job_description=getattr(payload, "job_description", None),
        posting_date=getattr(payload, "posting_date", None),
        employment_type=getattr(payload, "employment_type", None),
        raw_payload={"gmail_message_id": message_id, "connector": getattr(payload, "source_type", None)},
    )


def _discovered_from_gemini_extraction(extraction: Any, *, message_id: str, index: int, fallback_url: str | None) -> DiscoveredJob | None:
    title = getattr(extraction, "job_title", None)
    company = getattr(extraction, "company_name", None)
    if not title or not company:
        return None
    digest = hashlib.sha1(f"{title}|{company}|{fallback_url or ''}".encode("utf-8")).hexdigest()[:12]
    return DiscoveredJob(
        source_job_id=f"gmail:{message_id}:{digest}",
        canonical_url=getattr(extraction, "application_url", None) or fallback_url,
        company_name=str(company),
        job_title=str(title),
        location=getattr(extraction, "location", None),
        work_mode=infer_work_mode(
            getattr(extraction, "location", None),
            getattr(extraction, "employment_type", None),
            getattr(extraction, "job_description", None),
        ),
        experience_required=getattr(extraction, "experience_required", None),
        required_skills=list(getattr(extraction, "required_skills", None) or []),
        preferred_skills=list(getattr(extraction, "preferred_skills", None) or []),
        job_description=getattr(extraction, "job_description", None),
        posting_date=getattr(extraction, "posting_date", None),
        employment_type=getattr(extraction, "employment_type", None),
        raw_payload={"gmail_message_id": message_id, "source": "gemini_email_snippet"},
    )


def resolve_alert_url_to_job(
    url: str,
    *,
    snippet: str,
    message_id: str,
    index: int,
) -> DiscoveredJob | None:
    """Resolve one alert URL/card into a DiscoveredJob without auth-wall scraping."""
    from app.connectors import detect_connector

    if is_public_ats_url(url):
        connector = detect_connector(url)
        if connector is None:
            return None
        try:
            payload = connector.fetch(url)
        except (UnsafeUrlError, ManualFallbackRequiredError) as exc:
            logger.info("Public ATS resolve failed for %s: %s", url, exc)
            return None
        return _discovered_from_connector_payload(payload, message_id=message_id, index=index)

    if is_auth_walled_url(url) or snippet:
        # Never scrape LinkedIn/Naukri/etc. Use email snippet + Gemini.
        from app.ai.gemini_client import GeminiClientError, extract_from_text

        body = snippet.strip() or f"Job alert link: {url}"
        try:
            extraction = extract_from_text(
                f"Extract the job posting details from this job-alert email card.\n"
                f"Application URL (may be auth-walled; do not invent facts): {url}\n\n{body}",
                profile_summaries=[],
            )
        except GeminiClientError as exc:
            logger.info("Gemini email extraction failed: %s", exc)
            return None
        return _discovered_from_gemini_extraction(
            extraction,
            message_id=message_id,
            index=index,
            fallback_url=url,
        )
    return None


def list_gmail_alert_jobs(
    db: Session,
    profile_id: str,
    *,
    query: str | None = None,
    max_messages: int = DEFAULT_MAX_MESSAGES,
) -> list[DiscoveredJob]:
    """Poll Gmail for job alerts and return normalized DiscoveredJob rows."""
    if _gmail_list_override is not None:
        return list(_gmail_list_override(db, profile_id, query=query, max_messages=max_messages))

    credentials = get_credentials(profile_id)
    from googleapiclient.discovery import build

    service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
    search_query = (query or "").strip() or resolve_gmail_alert_query()
    response = (
        service.users()
        .messages()
        .list(userId="me", q=search_query, maxResults=max(1, min(max_messages, 50)))
        .execute()
    )
    message_refs = response.get("messages") or []
    discovered: list[DiscoveredJob] = []

    for ref in message_refs:
        message_id = str(ref.get("id") or "")
        if not message_id:
            continue
        if is_gmail_message_processed(db, message_id):
            continue
        full = (
            service.users()
            .messages()
            .get(userId="me", id=message_id, format="full")
            .execute()
        )
        payload = full.get("payload") or {}
        text, html = _decode_body(payload)
        links = _extract_links(html, text)
        cards = _card_snippets_from_html(html) or ([text[:6000]] if text else [])

        # Prefer pairing links with nearby card text; fall back to links alone.
        index = 0
        used_urls: set[str] = set()
        for card in cards:
            card_links = _extract_links("", card) or [link for link in links if link not in used_urls][:1]
            if not card_links and links:
                card_links = [links[0]]
            for link in card_links:
                if link in used_urls:
                    continue
                job = resolve_alert_url_to_job(link, snippet=card, message_id=message_id, index=index)
                used_urls.add(link)
                index += 1
                if job is not None:
                    # Stamp message id for orchestrator audit / dedupe marker.
                    raw = dict(job.raw_payload or {})
                    raw["gmail_message_id"] = message_id
                    job = job.model_copy(update={"raw_payload": raw})
                    discovered.append(job)

        if not cards and links:
            for link in links[:5]:
                job = resolve_alert_url_to_job(link, snippet=text[:4000], message_id=message_id, index=index)
                index += 1
                if job is not None:
                    raw = dict(job.raw_payload or {})
                    raw["gmail_message_id"] = message_id
                    discovered.append(job.model_copy(update={"raw_payload": raw}))

        # If nothing extractable, still mark as processed via a placeholder DiscoveredJob? 
        # Leave unprocessed so a later Gemini/key fix can retry — only mark on successful ingest.
        # Orchestrator will mark via JobImport.source_url=gmail:{message_id}.

    return discovered


class GmailAlertsConnector:
    name = "gmail_alerts"

    def list_alerts(self, db: Session, profile_id: str, query: str | None = None) -> list[DiscoveredJob]:
        return list_gmail_alert_jobs(db, profile_id, query=query)
