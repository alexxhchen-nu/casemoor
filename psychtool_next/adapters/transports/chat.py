"""Shared OpenAI-compatible chat call used by the ``http`` and ``vertex`` transports.

The approved content is posted unchanged, so the bytes that leave are the bytes
whose hash the reviewer approved. Once the request is handed to the client, any
failure (timeout, connection error, error status, malformed or oversized reply)
is an ambiguous delivery and raises ``DeliveryUncertainError``. Nothing here
retries.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Final

from psychtool_next.adapters.transports.client import (
    HTTP_TIMEOUT_SECONDS,
    MAX_REPLY_BYTES,
    HttpClient,
)
from psychtool_next.adapters.transports.errors import REASON_CREDENTIAL_INVALID, TransportRefused
from psychtool_next.domain.egress import DeliveryUncertainError

CHAT_PATH: Final = "/chat/completions"
_CREDENTIAL_RE: Final = re.compile(r"[\x21-\x7e]+")

ClientFactory = Callable[[], HttpClient]


def checked_credential(value: str) -> str:
    """Return ``value`` if it is safe in a header, else refuse (no header injection)."""
    if not _CREDENTIAL_RE.fullmatch(value):
        raise TransportRefused(REASON_CREDENTIAL_INVALID)
    return value


def post_chat(
    client_factory: ClientFactory,
    destination: str,
    content: str,
    bearer: str | None,
) -> str:
    """POST ``content`` to ``<destination>/chat/completions`` and return the reply text."""
    url = destination.rstrip("/") + CHAT_PATH
    headers = {"Content-Type": "application/json"}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    body = content.encode("utf-8")
    try:
        raw = client_factory().post(
            url,
            headers=headers,
            body=body,
            timeout=HTTP_TIMEOUT_SECONDS,
            max_bytes=MAX_REPLY_BYTES,
        )
        if len(raw) > MAX_REPLY_BYTES:
            raise ValueError("reply too large")
        reply = json.loads(raw.decode("utf-8"))["choices"][0]["message"]["content"]
        if not isinstance(reply, str):
            raise ValueError("reply is not text")
    except Exception:
        # The request may have been delivered; never echo the cause.
        raise DeliveryUncertainError("delivery outcome unknown") from None
    return reply
