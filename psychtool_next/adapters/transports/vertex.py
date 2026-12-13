"""Vertex AI ``vertex`` transport (OpenAI-compatible, stdlib only; ADR 0022).

Allowed only where the profile policy allows it: a synthetic profile. The real
profile rejects every non-local endpoint on every transport (ADR 0003), and a
Vertex endpoint is never local.

The access token comes from ``PSYCHTOOL_VERTEX_ACCESS_TOKEN`` and is read when
a request is sent, never at construction, and is never stored in a config, a
file or a log. A missing token fails closed. Application default credentials
are never probed and no Google SDK is imported. Google AI Studio endpoints and
any host that is not a Vertex host are refused.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Final

from psychtool_next.adapters.transports.chat import (
    ClientFactory,
    checked_credential,
    post_chat,
)
from psychtool_next.adapters.transports.client import UrllibClient
from psychtool_next.adapters.transports.endpoints import is_ai_studio_endpoint, is_vertex_endpoint
from psychtool_next.adapters.transports.errors import (
    REASON_AI_STUDIO,
    REASON_NOT_VERTEX,
    REASON_TOKEN_MISSING,
    TransportRefused,
)
from psychtool_next.domain.profile_policy import Rejected, check

TRANSPORT_NAME = "vertex"
ENV_VERTEX_ACCESS_TOKEN: Final = "PSYCHTOOL_VERTEX_ACCESS_TOKEN"  # noqa: S105 - variable name

TokenProvider = Callable[[], str]


def token_from_env() -> str:
    """Read the token from the environment now. Empty or absent fails closed."""
    token = os.environ.get(ENV_VERTEX_ACCESS_TOKEN, "").strip()
    if not token:
        raise TransportRefused(REASON_TOKEN_MISSING)
    return token


class VertexTransport:
    """POST the approved envelope unchanged to a Vertex OpenAI-compatible endpoint."""

    def __init__(
        self,
        *,
        profile: str,
        token_provider: TokenProvider = token_from_env,
        client_factory: ClientFactory = UrllibClient,
    ) -> None:
        self._profile = profile
        self._token_provider = token_provider
        self._client_factory = client_factory

    def __repr__(self) -> str:
        return f"VertexTransport(profile={self._profile!r})"

    def _token(self) -> str:
        try:
            token = self._token_provider().strip()
        except TransportRefused:
            raise
        except Exception:
            raise TransportRefused(REASON_TOKEN_MISSING) from None
        if not token:
            raise TransportRefused(REASON_TOKEN_MISSING)
        return checked_credential(token)

    def check_ready(self, destination: str) -> None:
        """Refuse, without building a request, unless this send is allowed."""
        self._ready(destination)

    def _ready(self, destination: str) -> str:
        """Order: profile policy, AI Studio, Vertex host, then the token. Returns the token."""
        verdict = check(self._profile, TRANSPORT_NAME, destination)
        if isinstance(verdict, Rejected):
            raise TransportRefused(verdict.reason)
        if is_ai_studio_endpoint(destination):
            raise TransportRefused(REASON_AI_STUDIO)
        if not is_vertex_endpoint(destination):
            raise TransportRefused(REASON_NOT_VERTEX)
        return self._token()

    def send(self, destination: str, content: str) -> str:
        token = self._ready(destination)
        return post_chat(self._client_factory, destination, content, token)
