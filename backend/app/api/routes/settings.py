"""Settings routes — Gemini keyring helpers (no .env secrets)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.ai.gemini_client import (
    GeminiClientError,
    delete_gemini_api_key,
    gemini_key_status,
    save_gemini_api_key,
)
from app.schemas.settings import GeminiKeyUpdate, GeminiStatusRead

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/gemini-status", response_model=GeminiStatusRead)
def get_gemini_status() -> GeminiStatusRead:
    return GeminiStatusRead.model_validate(gemini_key_status())


@router.post("/gemini-key", response_model=GeminiStatusRead)
def upsert_gemini_key(payload: GeminiKeyUpdate) -> GeminiStatusRead:
    try:
        save_gemini_api_key(payload.api_key)
    except GeminiClientError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Unable to store key in OS keyring: {exc}",
        ) from exc
    return GeminiStatusRead.model_validate(gemini_key_status())


@router.delete("/gemini-key", response_model=GeminiStatusRead)
def remove_gemini_key() -> GeminiStatusRead:
    try:
        delete_gemini_api_key()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Unable to delete key from OS keyring: {exc}",
        ) from exc
    return GeminiStatusRead.model_validate(gemini_key_status())
