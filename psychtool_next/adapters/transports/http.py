"""Local OpenAI-compatible ``http`` transport.

Accepts loopback endpoints only, in every profile (ADR 0003): the profile policy
rejects any other host for this transport. The check runs in ``check_ready`` and
again inside ``send``, before any request or client is built.
"""

from __future__ import annotations

from psychtool_next.adapters.transports.chat import (
    ClientFactory,
    checked_credential,
    post_chat,
)
from psychtool_next.adapters.transports.client import UrllibClient
from psychtool_next.adapters.transports.endpoints import is_ai_studio_endpoint
from psychtool_next.adapters.transports.errors import (
    REASON_AI_STUDIO,
    TransportRefused,
)
from psychtool_next.domain.profile_policy import Rejected, check

TRANSPORT_NAME = "http"


class HttpTransport:
    """POST the approved envelope unchanged to ``<destination>/chat/completions``.

    ``profile`` defaults to ``real``, the strictest, so a caller that forgets it
    still gets loopback-only behaviour.
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        profile: str = "real",
        client_factory: ClientFactory = UrllibClient,
    ) -> None:
        self._api_key = api_key
        self._profile = profile
        self._client_factory = client_factory

    def __repr__(self) -> str:
        return f"HttpTransport(profile={self._profile!r})"

    def check_ready(self, destination: str) -> None:
        """Refuse, without building a request, unless this send is allowed."""
        verdict = check(self._profile, TRANSPORT_NAME, destination)
        if isinstance(verdict, Rejected):
            raise TransportRefused(verdict.reason)
        if is_ai_studio_endpoint(destination):
            raise TransportRefused(REASON_AI_STUDIO)
        if self._api_key:
            checked_credential(self._api_key)

    def send(self, destination: str, content: str) -> str:
        self.check_ready(destination)
        return post_chat(self._client_factory, destination, content, self._api_key)
