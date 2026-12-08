"""SSRF-safe URL validation and HTTP fetching with redirect hop checks."""

from __future__ import annotations

import ipaddress
import socket
from typing import Iterable
from urllib.parse import urljoin, urlparse

import httpx

SAFE_PORTS = frozenset({80, 443})
DEFAULT_TIMEOUT = 15.0
MAX_REDIRECTS = 5


class UnsafeUrlError(ValueError):
    """Raised when a URL points at a disallowed host/scheme/port/IP."""


class UrlFetchTimeoutError(TimeoutError):
    """Raised when an outbound fetch times out."""


class ManualFallbackRequiredError(RuntimeError):
    """Raised when the remote page requires human screenshot/paste fallback."""

    def __init__(self, reason: str, *, status_code: int | None = None):
        super().__init__(reason)
        self.reason = reason
        self.status_code = status_code


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_multicast or ip.is_reserved:
        return True
    # Explicit cloud metadata / link-local ranges
    if isinstance(ip, ipaddress.IPv4Address):
        if ip in ipaddress.ip_network("169.254.0.0/16"):
            return True
        if ip in ipaddress.ip_network("127.0.0.0/8"):
            return True
    if isinstance(ip, ipaddress.IPv6Address):
        if ip in ipaddress.ip_network("fe80::/10"):
            return True
        if ip == ipaddress.IPv6Address("::1"):
            return True
    return False


def _resolve_host_ips(hostname: str) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror as exc:
        raise UnsafeUrlError(f"Unable to resolve host '{hostname}'.") from exc
    ips: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    for info in infos:
        addr = info[4][0]
        try:
            ips.append(ipaddress.ip_address(addr))
        except ValueError:
            continue
    if not ips:
        raise UnsafeUrlError(f"No IP addresses resolved for host '{hostname}'.")
    return ips


def validate_url_safety(url: str, *, allowed_ports: Iterable[int] | None = None) -> str:
    """
    Validate scheme/port/DNS against SSRF rules.

    Returns the cleaned URL string. Does not fetch.
    """
    cleaned = (url or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise UnsafeUrlError("Only http and https URLs are allowed.")
    if not parsed.hostname:
        raise UnsafeUrlError("URL must include a hostname.")

    hostname = parsed.hostname.lower()
    if hostname in {"localhost"} or hostname.endswith(".localhost"):
        raise UnsafeUrlError("Loopback hostnames are not allowed.")

    port = parsed.port
    if port is None:
        port = 443 if parsed.scheme == "https" else 80
    allowed = set(allowed_ports or SAFE_PORTS)
    if port not in allowed:
        raise UnsafeUrlError(f"Port {port} is not allowed.")

    # Literal IP host
    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None
    if literal_ip is not None:
        if _is_blocked_ip(literal_ip):
            raise UnsafeUrlError("URL resolves to a blocked IP range.")
        return cleaned

    for ip in _resolve_host_ips(hostname):
        if _is_blocked_ip(ip):
            raise UnsafeUrlError(f"Host '{hostname}' resolves to a blocked IP ({ip}).")
    return cleaned


def safe_http_get(
    url: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    max_redirects: int = MAX_REDIRECTS,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    """
    Fetch a URL while re-validating every redirect hop against SSRF rules.
    """
    current = validate_url_safety(url)
    request_headers = {
        "User-Agent": "job-assistant-local/1F",
        **(headers or {}),
    }

    try:
        with httpx.Client(follow_redirects=False, timeout=timeout) as client:
            for _ in range(max_redirects + 1):
                validate_url_safety(current)
                response = client.get(current, headers=request_headers)
                if response.is_redirect or response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location:
                        raise UnsafeUrlError("Redirect response missing Location header.")
                    next_url = urljoin(current, location)
                    # Login walls often redirect to auth hosts — treat as manual fallback
                    # only after validating the next hop is still SSRF-safe.
                    validate_url_safety(next_url)
                    lowered = next_url.lower()
                    if any(
                        token in lowered
                        for token in ("/login", "/signin", "/auth/", "accounts.google", "okta.com", "login.microsoft")
                    ):
                        raise ManualFallbackRequiredError(
                            "URL redirected to a login/auth wall. Use screenshot upload or paste text.",
                            status_code=response.status_code,
                        )
                    current = next_url
                    continue
                return response
    except httpx.TimeoutException as exc:
        raise UrlFetchTimeoutError("URL fetch timed out.") from exc
    except (UnsafeUrlError, ManualFallbackRequiredError, UrlFetchTimeoutError):
        raise
    except Exception as exc:  # noqa: BLE001
        raise UnsafeUrlError(f"URL fetch failed: {exc}") from exc

    raise UnsafeUrlError("Too many redirects while fetching URL.")
