"""The HTTP client seam: one POST, bounded in time and size, no proxy, no redirect.

Transports build a request only after the profile policy allowed it, then hand
it to an ``HttpClient``. Tests inject a recording client, so no test needs a
socket. Any failure raises; the transport maps it to an uncertain delivery.
"""

from __future__ import annotations

import urllib.request
from collections.abc import Mapping
from email.message import Message
from typing import IO, Final, Protocol

HTTP_TIMEOUT_SECONDS: Final = 120
MAX_REPLY_BYTES: Final = 1024 * 1024


class HttpClient(Protocol):
    """POST ``body`` to ``url`` and return the raw reply, at most ``max_bytes + 1`` long."""

    def post(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        body: bytes,
        timeout: float,
        max_bytes: int,
    ) -> bytes: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect could leave the endpoint the policy checked, so it is never followed."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: Message,
        newurl: str,
    ) -> urllib.request.Request | None:
        return None


class UrllibClient:
    """Stdlib client. Bypasses system proxies and never follows a redirect."""

    def post(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        body: bytes,
        timeout: float,
        max_bytes: int,
    ) -> bytes:
        if not url.startswith(("http://", "https://")):
            raise ValueError("not an http(s) URL")
        request = urllib.request.Request(  # noqa: S310 - scheme checked above
            url, data=body, headers=dict(headers), method="POST"
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        with opener.open(request, timeout=timeout) as response:
            raw: bytes = response.read(max_bytes + 1)
        return raw
