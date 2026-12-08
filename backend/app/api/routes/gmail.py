"""Per-profile Gmail OAuth connect / callback / status routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.gmail import GmailConnectResponse, GmailOAuthClientUpdate, GmailStatusRead
from app.services import discovery_service
from app.services.discovery_service import DiscoveryNotFoundError
from app.services.gmail_oauth_service import (
    GmailOAuthError,
    build_authorization_url,
    disconnect_gmail,
    exchange_code_for_tokens,
    get_connection_status,
    save_oauth_client_config,
)

router = APIRouter(tags=["gmail"])
profile_router = APIRouter(prefix="/profiles/{profile_id}/gmail", tags=["gmail"])


def _ensure_profile(db: Session, profile_id: str) -> None:
    try:
        discovery_service._require_profile(db, profile_id)
    except DiscoveryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@profile_router.get("/status", response_model=GmailStatusRead)
def gmail_status(profile_id: str, db: Session = Depends(get_db)) -> GmailStatusRead:
    _ensure_profile(db, profile_id)
    return GmailStatusRead.model_validate(get_connection_status(profile_id))


@profile_router.get("/connect", response_model=GmailConnectResponse)
def gmail_connect(profile_id: str, db: Session = Depends(get_db)) -> GmailConnectResponse:
    _ensure_profile(db, profile_id)
    try:
        payload = build_authorization_url(profile_id)
    except GmailOAuthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return GmailConnectResponse.model_validate(payload)


@profile_router.get("/callback", response_class=HTMLResponse)
def gmail_callback(
    profile_id: str,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    _ensure_profile(db, profile_id)
    if error:
        return HTMLResponse(
            f"<html><body><h1>Gmail connect failed</h1><p>{error}</p></body></html>",
            status_code=400,
        )
    if not code or not state:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing code or state.")
    try:
        result = exchange_code_for_tokens(profile_id=profile_id, code=code, state=state)
    except GmailOAuthError as exc:
        return HTMLResponse(
            f"<html><body><h1>Gmail connect failed</h1><p>{exc}</p></body></html>",
            status_code=400,
        )
    email = result.get("email") or "(unknown)"
    return HTMLResponse(
        "<html><body>"
        "<h1>Gmail connected</h1>"
        f"<p>Profile linked to <strong>{email}</strong>.</p>"
        "<p>You can close this window and return to Job Assistant.</p>"
        "</body></html>"
    )


@profile_router.delete("/disconnect", response_model=GmailStatusRead)
def gmail_disconnect(profile_id: str, db: Session = Depends(get_db)) -> GmailStatusRead:
    _ensure_profile(db, profile_id)
    return GmailStatusRead.model_validate(disconnect_gmail(profile_id))


@router.post("/settings/gmail-oauth-client", response_model=dict)
def store_gmail_oauth_client(payload: GmailOAuthClientUpdate) -> dict:
    """Store Google OAuth client_id/secret in OS keyring (not tokens, not Git)."""
    try:
        save_oauth_client_config(payload.client_id, payload.client_secret)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Unable to store OAuth client in keyring: {exc}",
        ) from exc
    return {"stored": True}
