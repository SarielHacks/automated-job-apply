"""Google Gemini client (google-genai). Isolated import of `from google import genai`."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Optional

import keyring

from app.ai.prompts import job_extraction as prompts
from app.ai.schemas.job_extraction import JobExtraction
from app.config import (
    KEYRING_GEMINI_USERNAME,
    KEYRING_SERVICE_NAME,
    resolve_gemini_model_id,
)

# Test-only override; never read from .env / source-committed secrets.
_api_key_override: str | None = None
_client_override: Any | None = None


class GeminiClientError(RuntimeError):
    """Raised when Gemini cannot be called or returns unusable output."""


def set_api_key_override(api_key: str | None) -> None:
    """Dependency-injection hook for tests. Production code should use OS keyring."""
    global _api_key_override
    _api_key_override = api_key


def set_client_override(client: Any | None) -> None:
    """Replace the underlying google-genai client (used by mocked pytest suites)."""
    global _client_override
    _client_override = client


def clear_overrides() -> None:
    set_api_key_override(None)
    set_client_override(None)


def get_gemini_api_key() -> str | None:
    if _api_key_override:
        return _api_key_override
    try:
        return keyring.get_password(KEYRING_SERVICE_NAME, KEYRING_GEMINI_USERNAME)
    except Exception:  # noqa: BLE001 - keyring backend may be unavailable in CI
        return None


def save_gemini_api_key(api_key: str) -> None:
    cleaned = api_key.strip()
    if not cleaned:
        raise GeminiClientError("Gemini API key cannot be empty.")
    keyring.set_password(KEYRING_SERVICE_NAME, KEYRING_GEMINI_USERNAME, cleaned)


def delete_gemini_api_key() -> None:
    try:
        keyring.delete_password(KEYRING_SERVICE_NAME, KEYRING_GEMINI_USERNAME)
    except keyring.errors.PasswordDeleteError:
        return


def gemini_key_status() -> dict[str, Any]:
    key = get_gemini_api_key()
    configured = bool(key)
    masked = None
    if key:
        masked = ("*" * max(0, len(key) - 4)) + key[-4:]
    return {
        "configured": configured,
        "masked_key": masked,
        "model_id": resolve_gemini_model_id(),
        "keyring_service": KEYRING_SERVICE_NAME,
    }


def _build_client(api_key: str):
    if _client_override is not None:
        return _client_override
    from google import genai  # isolated per IMPLEMENTATION_SPEC

    return genai.Client(api_key=api_key)


def extract_job_from_parts(
    *,
    user_text: str,
    image_parts: list[tuple[bytes, str]] | None = None,
    profile_summaries: list[dict[str, Any]] | None = None,
    model_id: str | None = None,
    api_key_provider: Callable[[], str | None] | None = None,
) -> JobExtraction:
    """
    Run a single multimodal/text Gemini request and validate as JobExtraction.

    image_parts: list of (bytes, mime_type)
    """
    provider = api_key_provider or get_gemini_api_key
    api_key = provider()
    if not api_key:
        raise GeminiClientError(
            "Gemini API key is not configured. Save it via Settings (OS keyring)."
        )

    from google.genai import types  # local import keeps google package edge in this module

    system_instruction = prompts.build_system_instruction(profile_summaries or [])
    contents: list[Any] = [user_text]
    for payload, mime_type in image_parts or []:
        contents.append(types.Part.from_bytes(data=payload, mime_type=mime_type))

    client = _build_client(api_key)
    resolved_model = model_id or resolve_gemini_model_id()
    try:
        response = client.models.generate_content(
            model=resolved_model,
            contents=contents,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=JobExtraction,
                system_instruction=system_instruction,
            ),
        )
    except Exception as exc:  # noqa: BLE001 - normalize provider failures
        message = str(exc)
        lowered = message.lower()
        if "429" in message or "rate" in lowered:
            raise GeminiClientError("Gemini rate limit exceeded. Try again shortly.") from exc
        if "timeout" in lowered or "timed out" in lowered:
            raise GeminiClientError("Gemini request timed out.") from exc
        raise GeminiClientError(f"Gemini request failed: {message}") from exc

    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, JobExtraction):
        return parsed

    raw_text = getattr(response, "text", None)
    if not raw_text:
        raise GeminiClientError("Gemini returned an empty extraction response.")
    try:
        return JobExtraction.model_validate_json(raw_text)
    except Exception as exc:  # noqa: BLE001
        raise GeminiClientError("Gemini response did not match JobExtraction schema.") from exc


def extract_from_images(
    images: list[tuple[bytes, str]],
    profile_summaries: list[dict[str, Any]],
    *,
    model_id: str | None = None,
) -> JobExtraction:
    if not images:
        raise GeminiClientError("At least one processed image is required for multimodal extraction.")
    return extract_job_from_parts(
        user_text=prompts.USER_PROMPT_IMAGES,
        image_parts=images,
        profile_summaries=profile_summaries,
        model_id=model_id,
    )


def extract_from_text(
    text: str,
    profile_summaries: list[dict[str, Any]],
    *,
    model_id: str | None = None,
) -> JobExtraction:
    cleaned = text.strip()
    if not cleaned:
        raise GeminiClientError("Pasted text is empty.")
    return extract_job_from_parts(
        user_text=f"{prompts.USER_PROMPT_TEXT}\n\n---\n{cleaned}",
        image_parts=None,
        profile_summaries=profile_summaries,
        model_id=model_id,
    )


def extract_from_url_text(
    url: str,
    page_text: str,
    profile_summaries: list[dict[str, Any]],
    *,
    model_id: str | None = None,
) -> JobExtraction:
    body = page_text.strip() or "(No page text could be fetched; mark fields for review.)"
    return extract_job_from_parts(
        user_text=f"{prompts.USER_PROMPT_URL}\n\nURL: {url}\n\n---\n{body}",
        image_parts=None,
        profile_summaries=profile_summaries,
        model_id=model_id,
    )
