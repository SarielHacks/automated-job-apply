"""Per-profile Gmail OAuth 2.0 helpers — tokens live only in OS keyring."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlencode

import keyring
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from app.config import (
    DEFAULT_GMAIL_OAUTH_SCOPES,
    KEYRING_GMAIL_OAUTH_CLIENT_USERNAME,
    KEYRING_GMAIL_TOKEN_USERNAME,
    KEYRING_SERVICE_NAME,
    gmail_keyring_service_name,
    resolve_gmail_oauth_redirect_uri,
)

GMAIL_SCOPES = list(DEFAULT_GMAIL_OAUTH_SCOPES)

# In-memory OAuth state (profile-bound CSRF protection). Tests can clear via helper.
_pending_states: dict[str, dict[str, Any]] = {}
_state_signing_override: str | None = None
_client_override: dict[str, str] | None = None
_token_store_override: dict[str, str] = {}


class GmailOAuthError(ValueError):
    pass


def set_client_override(client: dict[str, str] | None) -> None:
    """Test hook for OAuth client_id/client_secret (never used for production secrets)."""
    global _client_override
    _client_override = client


def set_state_signing_override(secret: str | None) -> None:
    global _state_signing_override
    _state_signing_override = secret


def clear_test_overrides() -> None:
    set_client_override(None)
    set_state_signing_override(None)
    _pending_states.clear()
    _token_store_override.clear()


def _state_secret() -> str:
    if _state_signing_override:
        return _state_signing_override
    env = os.environ.get("GMAIL_OAUTH_STATE_SECRET", "").strip()
    if env:
        return env
    # Derive a stable local secret from machine-local keyring material when present;
    # fall back to a process-ephemeral secret (dev-only).
    existing = None
    try:
        existing = keyring.get_password(KEYRING_SERVICE_NAME, "gmail-oauth-state-secret")
    except Exception:  # noqa: BLE001
        existing = None
    if existing:
        return existing
    generated = secrets.token_urlsafe(32)
    try:
        keyring.set_password(KEYRING_SERVICE_NAME, "gmail-oauth-state-secret", generated)
    except Exception:  # noqa: BLE001
        pass
    return generated


def _sign_state(payload: dict[str, Any]) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    digest = hmac.new(_state_secret().encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{body}::{digest}"


def _verify_state(state: str) -> dict[str, Any]:
    try:
        body, digest = state.rsplit("::", 1)
    except ValueError as exc:
        raise GmailOAuthError("Invalid OAuth state.") from exc
    expected = hmac.new(_state_secret().encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, digest):
        raise GmailOAuthError("OAuth state signature mismatch.")
    payload = json.loads(body)
    if int(payload.get("exp", 0)) < int(time.time()):
        raise GmailOAuthError("OAuth state expired. Start connect again.")
    return payload


def get_oauth_client_config() -> dict[str, str]:
    """Load Google OAuth client_id/client_secret from keyring or local env (never hardcoded)."""
    if _client_override is not None:
        return dict(_client_override)

    client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "").strip()
    if client_id and client_secret:
        return {"client_id": client_id, "client_secret": client_secret}

    try:
        raw = keyring.get_password(KEYRING_SERVICE_NAME, KEYRING_GMAIL_OAUTH_CLIENT_USERNAME)
    except Exception as exc:  # noqa: BLE001
        raise GmailOAuthError(f"Unable to read Gmail OAuth client from keyring: {exc}") from exc
    if not raw:
        raise GmailOAuthError(
            "Gmail OAuth client is not configured. Store client_id/client_secret in OS keyring "
            f"({KEYRING_SERVICE_NAME}/{KEYRING_GMAIL_OAUTH_CLIENT_USERNAME}) or set "
            "GOOGLE_OAUTH_CLIENT_ID / GOOGLE_OAUTH_CLIENT_SECRET for local use."
        )
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise GmailOAuthError("Gmail OAuth client keyring value must be JSON.") from exc
    client_id = str(data.get("client_id") or "").strip()
    client_secret = str(data.get("client_secret") or "").strip()
    if not client_id or not client_secret:
        raise GmailOAuthError("Gmail OAuth client JSON must include client_id and client_secret.")
    return {"client_id": client_id, "client_secret": client_secret}


def save_oauth_client_config(client_id: str, client_secret: str) -> None:
    payload = json.dumps(
        {"client_id": client_id.strip(), "client_secret": client_secret.strip()},
        separators=(",", ":"),
    )
    keyring.set_password(KEYRING_SERVICE_NAME, KEYRING_GMAIL_OAUTH_CLIENT_USERNAME, payload)


def _read_token_json(profile_id: str) -> dict[str, Any] | None:
    if profile_id in _token_store_override:
        return json.loads(_token_store_override[profile_id])
    try:
        raw = keyring.get_password(gmail_keyring_service_name(profile_id), KEYRING_GMAIL_TOKEN_USERNAME)
    except Exception:  # noqa: BLE001
        return None
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _write_token_json(profile_id: str, payload: dict[str, Any]) -> None:
    serialized = json.dumps(payload)
    if profile_id in _token_store_override or os.environ.get("GMAIL_TOKEN_MEMORY_STORE") == "1":
        _token_store_override[profile_id] = serialized
        return
    keyring.set_password(
        gmail_keyring_service_name(profile_id),
        KEYRING_GMAIL_TOKEN_USERNAME,
        serialized,
    )


def _delete_token_json(profile_id: str) -> None:
    _token_store_override.pop(profile_id, None)
    try:
        keyring.delete_password(gmail_keyring_service_name(profile_id), KEYRING_GMAIL_TOKEN_USERNAME)
    except keyring.errors.PasswordDeleteError:
        return
    except Exception:  # noqa: BLE001
        return


def build_authorization_url(profile_id: str) -> dict[str, str]:
    client = get_oauth_client_config()
    redirect_uri = resolve_gmail_oauth_redirect_uri(profile_id)
    nonce = secrets.token_urlsafe(16)
    payload = {
        "profile_id": profile_id,
        "nonce": nonce,
        "exp": int(time.time()) + 600,
        "redirect_uri": redirect_uri,
    }
    state = _sign_state(payload)
    _pending_states[nonce] = payload

    params = {
        "client_id": client["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(GMAIL_SCOPES),
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "consent",
        "state": state,
    }
    return {
        "authorization_url": "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params),
        "state": state,
        "redirect_uri": redirect_uri,
        "scopes": list(GMAIL_SCOPES),
    }


def exchange_code_for_tokens(
    *,
    profile_id: str,
    code: str,
    state: str,
) -> dict[str, Any]:
    from google_auth_oauthlib.flow import Flow

    verified = _verify_state(state)
    if verified.get("profile_id") != profile_id:
        raise GmailOAuthError("OAuth state does not match profile_id.")
    nonce = verified.get("nonce")
    if nonce not in _pending_states:
        # Allow verified signed state even if process restarted; still bind profile.
        pass
    else:
        _pending_states.pop(nonce, None)

    client = get_oauth_client_config()
    redirect_uri = verified.get("redirect_uri") or resolve_gmail_oauth_redirect_uri(profile_id)
    client_config = {
        "web": {
            "client_id": client["client_id"],
            "client_secret": client["client_secret"],
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [redirect_uri],
        }
    }
    flow = Flow.from_client_config(client_config, scopes=GMAIL_SCOPES, state=state)
    flow.redirect_uri = redirect_uri
    flow.fetch_token(code=code)
    credentials = flow.credentials
    email = _fetch_gmail_address(credentials)
    stored = {
        "token": credentials.token,
        "refresh_token": credentials.refresh_token,
        "token_uri": credentials.token_uri or "https://oauth2.googleapis.com/token",
        "client_id": credentials.client_id or client["client_id"],
        "client_secret": credentials.client_secret or client["client_secret"],
        "scopes": list(credentials.scopes or GMAIL_SCOPES),
        "expiry": credentials.expiry.isoformat() if credentials.expiry else None,
        "email": email,
        "saved_at": datetime.now(timezone.utc).isoformat(),
    }
    if not stored.get("refresh_token"):
        # Preserve prior refresh_token if Google omitted it on re-consent.
        prior = _read_token_json(profile_id) or {}
        if prior.get("refresh_token"):
            stored["refresh_token"] = prior["refresh_token"]
    _write_token_json(profile_id, stored)
    return {
        "connected": True,
        "email": email,
        "scopes": stored["scopes"],
        "expiry": stored.get("expiry"),
    }


def _fetch_gmail_address(credentials: Credentials) -> str | None:
    try:
        from googleapiclient.discovery import build

        service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
        profile = service.users().getProfile(userId="me").execute()
        return profile.get("emailAddress")
    except Exception:  # noqa: BLE001
        return None


def get_credentials(profile_id: str) -> Credentials:
    data = _read_token_json(profile_id)
    if not data or not data.get("token"):
        raise GmailOAuthError("Gmail is not connected for this profile.")

    client = None
    try:
        client = get_oauth_client_config()
    except GmailOAuthError:
        client = {
            "client_id": data.get("client_id"),
            "client_secret": data.get("client_secret"),
        }

    expiry = None
    if data.get("expiry"):
        try:
            expiry = datetime.fromisoformat(str(data["expiry"]))
        except ValueError:
            expiry = None

    credentials = Credentials(
        token=data.get("token"),
        refresh_token=data.get("refresh_token"),
        token_uri=data.get("token_uri") or "https://oauth2.googleapis.com/token",
        client_id=data.get("client_id") or client.get("client_id"),
        client_secret=data.get("client_secret") or client.get("client_secret"),
        scopes=data.get("scopes") or GMAIL_SCOPES,
    )
    if expiry is not None:
        credentials.expiry = expiry

    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        data.update(
            {
                "token": credentials.token,
                "expiry": credentials.expiry.isoformat() if credentials.expiry else None,
                "scopes": list(credentials.scopes or data.get("scopes") or GMAIL_SCOPES),
            }
        )
        _write_token_json(profile_id, data)
    return credentials


def get_connection_status(profile_id: str) -> dict[str, Any]:
    data = _read_token_json(profile_id)
    if not data:
        return {
            "connected": False,
            "email": None,
            "scopes": [],
            "expiry": None,
            "keyring_service": gmail_keyring_service_name(profile_id),
        }
    return {
        "connected": True,
        "email": data.get("email"),
        "scopes": list(data.get("scopes") or []),
        "expiry": data.get("expiry"),
        "keyring_service": gmail_keyring_service_name(profile_id),
    }


def disconnect_gmail(profile_id: str) -> dict[str, Any]:
    _delete_token_json(profile_id)
    return {
        "connected": False,
        "email": None,
        "scopes": [],
        "expiry": None,
        "keyring_service": gmail_keyring_service_name(profile_id),
    }
