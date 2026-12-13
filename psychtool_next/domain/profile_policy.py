"""Endpoint policy per profile and transport (R4.8, R4.9; ADR 0003, ADR 0022).

Pure code: no I/O, no DNS lookups, no imports from outer layers.

Rules:
- The default profile is ``fake`` and the default transport is ``fake``.
- A *local* endpoint is loopback only: ``localhost``, ``127.0.0.0/8`` or ``::1``.
- A local endpoint is allowed for every known profile and transport.
- A non-local endpoint is allowed only for the ``vertex`` transport in a
  synthetic profile (``fake`` or ``vertex``). The ``real`` profile never
  allows one, on any transport.
- Unknown profiles or transports, and endpoints that cannot be parsed
  unambiguously, are rejected (fail closed).
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from typing import Final, Literal
from urllib.parse import urlsplit

Profile = Literal["fake", "vertex", "real"]
Transport = Literal["fake", "http", "vertex"]

DEFAULT_PROFILE: Final[Profile] = "fake"
DEFAULT_TRANSPORT: Final[Transport] = "fake"

PROFILES: Final[frozenset[str]] = frozenset({"fake", "vertex", "real"})
TRANSPORTS: Final[frozenset[str]] = frozenset({"fake", "http", "vertex"})
SYNTHETIC_PROFILES: Final[frozenset[str]] = frozenset({"fake", "vertex"})

_ALLOWED_SCHEMES: Final[frozenset[str]] = frozenset({"http", "https"})

REASON_UNKNOWN_PROFILE: Final = "unknown_profile"
REASON_UNKNOWN_TRANSPORT: Final = "unknown_transport"
REASON_REAL_NON_LOCAL: Final = "real_profile_non_local_endpoint"
REASON_HTTP_NON_LOCAL: Final = "http_transport_non_local_endpoint"
REASON_NON_LOCAL: Final = "non_local_endpoint_not_permitted"


@dataclass(frozen=True)
class Allowed:
    """The combination is permitted."""


@dataclass(frozen=True)
class Rejected:
    """The combination is refused. ``reason`` is a fixed code, never input text."""

    reason: str


def is_local_endpoint(url: str) -> bool:
    """Return True only for a well-formed http(s) URL whose host is loopback.

    Anything ambiguous returns False: userinfo tricks, backslashes, control
    characters, trailing dots, non-dotted-quad IPv4 (decimal, octal, short
    forms), IPv6 zones, IPv4-mapped IPv6, and DNS names other than
    ``localhost``. Names are never resolved.
    """
    if not isinstance(url, str) or not url:
        return False
    if any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F or ch == "\\" for ch in url):
        return False
    try:
        parts = urlsplit(url)
        if parts.scheme.lower() not in _ALLOWED_SCHEMES:
            return False
        _ = parts.port  # raises ValueError on a malformed port
        host = parts.hostname
    except ValueError:
        return False
    if not host:
        return False
    # Reject a bracket mismatch that urlsplit might not flag, and any
    # userinfo marker left inside the host portion.
    if "@" in host or "[" in host or "]" in host or "%" in host:
        return False
    if host == "localhost":
        return True
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv4Address):
        # ip_address accepts only canonical dotted-quad, so decimal, octal
        # and short forms never get here.
        return addr in ipaddress.ip_network("127.0.0.0/8")
    return addr == ipaddress.IPv6Address("::1")


def check(profile: str, transport: str, endpoint: str) -> Allowed | Rejected:
    """Decide whether ``transport`` may use ``endpoint`` under ``profile``."""
    if profile not in PROFILES:
        return Rejected(REASON_UNKNOWN_PROFILE)
    if transport not in TRANSPORTS:
        return Rejected(REASON_UNKNOWN_TRANSPORT)
    if is_local_endpoint(endpoint):
        return Allowed()
    if profile == "real":
        return Rejected(REASON_REAL_NON_LOCAL)
    if transport == "http":
        return Rejected(REASON_HTTP_NON_LOCAL)
    if transport == "vertex":
        return Allowed()
    return Rejected(REASON_NON_LOCAL)


class ProfilePolicy:
    """Namespace for the policy check, matching the design's ``ProfilePolicy.check``."""

    @staticmethod
    def check(profile: str, transport: str, endpoint: str) -> Allowed | Rejected:
        return check(profile, transport, endpoint)
