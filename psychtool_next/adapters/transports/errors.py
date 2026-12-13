"""Fixed-message errors for transports. Messages never echo content, URLs or tokens."""

from __future__ import annotations

from typing import Final

REASON_AI_STUDIO: Final = "ai_studio_endpoint_forbidden"
REASON_NOT_VERTEX: Final = "not_a_vertex_endpoint"
REASON_BAD_SCHEME: Final = "endpoint_scheme_not_permitted"
REASON_BAD_ENDPOINT: Final = "endpoint_not_permitted"
REASON_TOKEN_MISSING: Final = "vertex_access_token_missing"  # noqa: S105 - fixed reason code
REASON_CREDENTIAL_INVALID: Final = "credential_not_permitted"
REASON_VERTEX_CONFIG: Final = "vertex_project_or_location_invalid"


class TransportRefused(Exception):
    """The transport refused before building any request. Nothing was sent.

    ``reason`` is a fixed code. ``str(exc)`` is that code, never input text.
    """

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)
