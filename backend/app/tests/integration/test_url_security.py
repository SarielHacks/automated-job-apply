"""SSRF URL security tests (Milestone 1F)."""

from __future__ import annotations

import ipaddress
import socket
from typing import Any

import httpx
import pytest

from app.utils.url_security import (
    ManualFallbackRequiredError,
    UnsafeUrlError,
    UrlFetchTimeoutError,
    safe_http_get,
    validate_url_safety,
)


def _fake_addrinfo(ip: str):
    def _inner(host: str, port: Any, *args: Any, **kwargs: Any):  # noqa: ANN401
        del host, port, args, kwargs
        family = socket.AF_INET6 if ":" in ip else socket.AF_INET
        sockaddr = (ip, 0, 0, 0) if family == socket.AF_INET6 else (ip, 0)
        return [(family, socket.SOCK_STREAM, 0, "", sockaddr)]

    return _inner


def test_localhost_url_is_rejected() -> None:
    with pytest.raises(UnsafeUrlError):
        validate_url_safety("http://localhost/admin")
    with pytest.raises(UnsafeUrlError):
        validate_url_safety("http://127.0.0.1/secret")


def test_private_ipv4_destination_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", _fake_addrinfo("10.0.0.8"))
    with pytest.raises(UnsafeUrlError):
        validate_url_safety("https://internal.example/jobs/1")


def test_loopback_ipv6_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", _fake_addrinfo("::1"))
    with pytest.raises(UnsafeUrlError):
        validate_url_safety("https://ipv6.example/jobs/1")


def test_link_local_metadata_destination_is_rejected() -> None:
    with pytest.raises(UnsafeUrlError):
        validate_url_safety("http://169.254.169.254/latest/meta-data")


def test_unsupported_scheme_is_rejected() -> None:
    with pytest.raises(UnsafeUrlError):
        validate_url_safety("file:///etc/passwd")
    with pytest.raises(UnsafeUrlError):
        validate_url_safety("ftp://example.com/job")


def test_redirect_to_private_ip_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def fake_getaddrinfo(host: str, port: Any, *args: Any, **kwargs: Any):  # noqa: ANN401
        del port, args, kwargs
        if host == "public.example":
            ip = "93.184.216.34"
        else:
            ip = "192.168.1.10"
        family = socket.AF_INET
        return [(family, socket.SOCK_STREAM, 0, "", (ip, 0))]

    class FakeResponse:
        def __init__(self, status_code: int, location: str | None = None):
            self.status_code = status_code
            self.headers = {"location": location} if location else {}

        @property
        def is_redirect(self) -> bool:
            return self.status_code in {301, 302, 303, 307, 308}

    class FakeClient:
        def __init__(self, *args: Any, **kwargs: Any):
            del args, kwargs

        def __enter__(self):
            return self

        def __exit__(self, *args: Any):
            return False

        def get(self, url: str, headers: dict | None = None):
            del headers
            calls["n"] += 1
            if "public.example" in url:
                return FakeResponse(302, "https://evil.internal/creds")
            return FakeResponse(200)

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    monkeypatch.setattr(httpx, "Client", FakeClient)
    with pytest.raises(UnsafeUrlError):
        safe_http_get("https://public.example/jobs/1")


def test_url_timeout_is_handled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", _fake_addrinfo("93.184.216.34"))

    class FakeClient:
        def __init__(self, *args: Any, **kwargs: Any):
            del args, kwargs

        def __enter__(self):
            return self

        def __exit__(self, *args: Any):
            return False

        def get(self, url: str, headers: dict | None = None):
            del url, headers
            raise httpx.TimeoutException("timeout")

    monkeypatch.setattr(httpx, "Client", FakeClient)
    with pytest.raises(UrlFetchTimeoutError):
        safe_http_get("https://example.com/jobs/1")
