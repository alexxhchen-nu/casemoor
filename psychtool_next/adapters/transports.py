"""Model transports: ``fake`` (offline) and ``http`` (local OpenAI-compatible).

Both implement the domain ``Transport`` protocol: ``send(destination, content)``
where ``content`` is the approved, stored payload (the JSON envelope) and the
return value is the reply text. A transport never decides policy. The caller has
already run ``ProfilePolicy.check`` and the egress state machine.

``vertex`` is not built here (ADR 0022 path, open item in WORKLOG.md); the
server refuses to send over it rather than guess.
"""

from __future__ import annotations

import json
import urllib.request
from typing import Final

FAKE_REPLY: Final = (
    "FAKE OFFLINE RESPONSE - synthetic placeholder only. No model was called and "
    "no network request was made. Replace this text with your own reviewed text "
    "before saving."
)
HTTP_TIMEOUT_SECONDS: Final = 120
MAX_REPLY_BYTES: Final = 1024 * 1024


class FakeTransport:
    """Offline, deterministic. Never opens a socket and never reads the content."""

    def send(self, destination: str, content: str) -> str:
        _ = destination, content
        return FAKE_REPLY


class HttpTransport:
    """POST the approved envelope unchanged to ``<destination>/chat/completions``.

    Bypasses system proxies so traffic goes directly to the (local) destination.
    The timeout and the reply size are bounded.
    """

    def __init__(self, api_key: str | None = None) -> None:
        self._api_key = api_key

    def send(self, destination: str, content: str) -> str:
        url = destination.rstrip("/") + "/chat/completions"
        if not url.startswith(("http://", "https://")):
            raise ValueError("destination is not an http(s) URL")
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        request = urllib.request.Request(  # noqa: S310 - scheme checked above
            url, data=content.encode("utf-8"), headers=headers, method="POST"
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_REPLY_BYTES + 1)
        if len(raw) > MAX_REPLY_BYTES:
            raise ValueError("reply too large")
        data = json.loads(raw.decode("utf-8"))
        reply = data["choices"][0]["message"]["content"]
        if not isinstance(reply, str):
            raise ValueError("reply is not text")
        return reply
