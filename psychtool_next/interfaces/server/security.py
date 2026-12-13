"""Local security baseline (ADR 0011): loopback Host check, per-start session
token, and strict security headers.

- Every request's ``Host`` header must name a loopback host, so a DNS-rebinding
  page that reaches the socket still fails.
- Every ``/api/*`` request except ``GET /api/health`` needs the per-start token
  in ``X-Psychtool-Token`` (constant-time compare on bytes). The browser gets it
  from a ``<meta name="psychtool-session">`` tag injected into the SPA shell.
  The token is never logged.
- Strict CSP and related headers go on every response, including the fixed 500
  that Starlette's outermost error middleware sends. That is why this is a pure
  ASGI wrapper around the whole built stack.

There is no CORS middleware: the SPA is same-origin with the API.
"""

from __future__ import annotations

import html
import re
import secrets
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any, Final

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

SESSION_HEADER: Final = "X-Psychtool-Token"
SESSION_META_NAME: Final = "psychtool-session"
API_PREFIX: Final = "/api/"
HEALTH_PATH: Final = "/api/health"
LOOPBACK_HOSTNAMES: Final = frozenset({"127.0.0.1", "localhost", "::1"})

# DESIGN.md section 3 (ADR 0011), plus the defaults that keep everything else same-origin.
CSP: Final = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; connect-src 'self'; font-src 'self'; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)
SECURITY_HEADERS: Final[dict[str, str]] = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}

_UNAUTHORIZED: Final = b'{"detail":"unauthorized"}'
_INVALID_HOST: Final = b'{"detail":"invalid host"}'


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def host_is_loopback(host_header: str | None) -> bool:
    """True when the Host header's hostname part is a loopback name."""
    if not host_header:
        return False
    value = host_header.strip()
    if not value:
        return False
    if value.startswith("["):
        end = value.find("]")
        if end == -1:
            return False
        hostname, rest = value[1:end], value[end + 1 :]
        port = rest[1:] if rest.startswith(":") else None
        if rest and port is None:
            return False
    else:
        hostname, _, port_text = value.partition(":")
        port = port_text if ":" in value else None
    if port is not None and not (port.isascii() and port.isdigit()):
        return False
    return hostname.lower() in LOOPBACK_HOSTNAMES


def inject_session_meta(index_html: str, session_token: str) -> str:
    """Insert the session-token meta tag into the SPA shell's ``<head>``."""
    meta = f'<meta name="{SESSION_META_NAME}" content="{html.escape(session_token, quote=True)}" />'
    match = re.search(r"<head[^>]*>", index_html, re.IGNORECASE)
    if match is None:
        return meta + index_html
    return index_html[: match.end()] + meta + index_html[match.end() :]


class LocalSecurityASGI:
    """Host check, token check and security headers, outside every other middleware."""

    def __init__(self, app: ASGIApp, session_token: str) -> None:
        self.app = app
        self._token = session_token.encode("utf-8")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(raw=message.setdefault("headers", []))
                for name, value in SECURITY_HEADERS.items():
                    headers[name] = value
            await send(message)

        request_headers = _header_map(scope)
        if not host_is_loopback(request_headers.get("host")):
            await _reply(send_with_headers, 400, _INVALID_HOST)
            return
        path = str(scope.get("path", ""))
        if path.startswith(API_PREFIX) and path != HEALTH_PATH:
            presented = request_headers.get(SESSION_HEADER.lower(), b"")
            if not secrets.compare_digest(presented_bytes(presented), self._token):
                await _reply(send_with_headers, 401, _UNAUTHORIZED)
                return
        await self.app(scope, receive, send_with_headers)


def presented_bytes(value: Any) -> bytes:
    if isinstance(value, bytes):
        return value
    return str(value).encode("utf-8", "surrogateescape")


def _header_map(scope: Scope) -> MutableMapping[str, Any]:
    """Lowercase header name -> value. ``host`` is decoded; the token stays bytes."""
    out: dict[str, Any] = {}
    for raw_name, raw_value in scope.get("headers", []):
        name = raw_name.decode("latin-1").lower()
        out[name] = raw_value if name == SESSION_HEADER.lower() else raw_value.decode("latin-1")
    return out


async def _reply(send: Callable[[Message], Awaitable[None]], status: int, body: bytes) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
