"""Server configuration (R4.8, R4.9; ADR 0003, 0011, 0022).

The default profile is ``fake`` and the default transport is ``fake``: nothing
opens a socket unless ``PSYCHTOOL_PROFILE`` or ``PSYCHTOOL_TRANSPORT`` says so.
Endpoint rules are decided by ``ProfilePolicy`` and applied when the app is
built, when a request is prepared and again when it is sent. The ``real``
profile rejects a non-local endpoint on every transport.

A ``fake`` transport with no endpoint has nothing to connect to, so it passes
without an endpoint. Any configured endpoint is checked, whatever the transport.

The API key comes only from the environment and is hidden from ``repr``.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from psychtool_next.adapters.transports import TransportRefused, vertex_openapi_base_url
from psychtool_next.domain.egress import Transport
from psychtool_next.domain.profile_policy import (
    DEFAULT_PROFILE,
    DEFAULT_TRANSPORT,
    PROFILES,
    TRANSPORTS,
    Allowed,
    ProfilePolicy,
)

LOOPBACK_HOSTS: Final = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_HOST: Final = "127.0.0.1"
DEFAULT_PORT: Final = 8000
MIN_TOKEN_LENGTH: Final = 32

REPO_ROOT: Final = Path(__file__).resolve().parents[3]
DEFAULT_DB_PATH: Final = REPO_ROOT / "local-data" / "psychtool_next.db"
DEFAULT_WEB_DIST: Final = REPO_ROOT / "web2" / "dist"


class ConfigError(ValueError):
    """The configuration is refused. ``reason`` is a fixed code, never input text."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class ServerConfig:
    db_path: Path = DEFAULT_DB_PATH
    profile: str = DEFAULT_PROFILE
    transport: str = DEFAULT_TRANSPORT
    base_url: str = ""
    model: str = ""
    api_key: str | None = field(default=None, repr=False)
    session_token: str | None = field(default=None, repr=False)
    web_dist: Path | None = DEFAULT_WEB_DIST
    # Injected transports by name (tests). A name
    # that is absent falls back to the built-in transport of that name.
    transports: Mapping[str, Transport] = field(default_factory=dict, repr=False)

    @property
    def data_tier(self) -> str:
        """``real`` only under the real profile; every other profile is synthetic."""
        return "real" if self.profile == "real" else "synthetic"

    def validate(self) -> None:
        """Raise ``ConfigError`` unless the profile, transport and endpoint may be used."""
        if self.profile not in PROFILES:
            raise ConfigError("unknown_profile")
        if self.transport not in TRANSPORTS:
            raise ConfigError("unknown_transport")
        if self.transport != "fake" and not self.base_url:
            raise ConfigError("endpoint_required")
        if self.base_url or self.transport != "fake":
            verdict = ProfilePolicy.check(self.profile, self.transport, self.base_url)
            if not isinstance(verdict, Allowed):
                raise ConfigError(verdict.reason)


def load_config(env: Mapping[str, str] | None = None) -> ServerConfig:
    """Build a config from environment variables. Unknown values are refused."""
    source = os.environ if env is None else env
    profile = source.get("PSYCHTOOL_PROFILE", DEFAULT_PROFILE).strip().lower() or DEFAULT_PROFILE
    if profile not in PROFILES:
        raise ConfigError("unknown_profile")
    default_transport = "vertex" if profile == "vertex" else DEFAULT_TRANSPORT
    transport = (
        source.get("PSYCHTOOL_TRANSPORT", default_transport).strip().lower() or default_transport
    )
    if transport not in TRANSPORTS:
        raise ConfigError("unknown_transport")
    db_override = source.get("PSYCHTOOL_DB_PATH")
    token = source.get("PSYCHTOOL_SESSION_TOKEN") or None
    if token is not None and len(token) < MIN_TOKEN_LENGTH:
        raise ConfigError("session_token_too_short")
    base_url = source.get("PSYCHTOOL_BASE_URL", "").strip()
    project = source.get("PSYCHTOOL_VERTEX_PROJECT", "").strip()
    location = source.get("PSYCHTOOL_VERTEX_LOCATION", "").strip()
    if transport == "vertex" and not base_url and project and location:
        try:
            base_url = vertex_openapi_base_url(project, location)
        except TransportRefused as refused:
            raise ConfigError(refused.reason) from None
    return ServerConfig(
        db_path=Path(db_override) if db_override else DEFAULT_DB_PATH,
        profile=profile,
        transport=transport,
        base_url=base_url,
        model=source.get("PSYCHTOOL_MODEL", "").strip(),
        api_key=source.get("PSYCHTOOL_API_KEY") or None,
        session_token=token,
    )
