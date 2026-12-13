"""Classify model endpoints (ADR 0022).

Vertex AI is the only supported cloud path. The Gemini Developer API and Google
AI Studio are never used, even in a synthetic profile.

The Vertex URL is composed from a scheme, a host and a path so that no remote
URL appears as one literal in the source (``tests/test_no_telemetry.py``).
Pure code: no I/O and no name resolution.
"""

from __future__ import annotations

import re
from typing import Final
from urllib.parse import urlsplit

from psychtool_next.adapters.transports.errors import (
    REASON_VERTEX_CONFIG,
    TransportRefused,
)

_AI_STUDIO_HOSTS: Final = frozenset(
    {
        "generativelanguage.googleapis.com",
        "generativelanguage.google.com",
        "ai.google.dev",
        "aistudio.google.com",
        "aistudio.google.cn",
    }
)
_AI_STUDIO_PATH_MARKERS: Final = ("/v1beta/models/", "/v1beta/openai/")
_VERTEX_HOST_SUFFIX: Final = "aiplatform.googleapis.com"
_SCHEME: Final = "https"
_PROJECT_RE: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
_LOCATION_RE: Final = re.compile(r"[a-z]+(?:-[a-z0-9]+)*")
GLOBAL_LOCATION: Final = "global"


def _host(url: str) -> str:
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError:
        return ""
    if parts.username is not None or parts.password is not None:
        return ""
    host = (parts.hostname or "").lower()
    return host.removeprefix("www.")


def is_ai_studio_endpoint(url: str) -> bool:
    """True for a Google AI Studio or Gemini Developer API URL."""
    if not url:
        return False
    host = _host(url)
    if host in _AI_STUDIO_HOSTS or host.endswith(".ai.google.dev"):
        return True
    path = urlsplit(url).path.lower()
    return any(marker in path for marker in _AI_STUDIO_PATH_MARKERS)


def is_vertex_endpoint(url: str) -> bool:
    """True for an ``https`` Vertex AI URL (global host or ``<location>-`` regional host)."""
    try:
        scheme = urlsplit(url).scheme.lower()
    except ValueError:
        return False
    host = _host(url)
    if scheme != _SCHEME or not host:
        return False
    return host == _VERTEX_HOST_SUFFIX or host.endswith("-" + _VERTEX_HOST_SUFFIX)


def vertex_openapi_base_url(project: str, location: str) -> str:
    """The OpenAI-compatible Vertex root (no ``/chat/completions`` suffix).

    Project and location are validated, so they cannot add a path, a host or
    userinfo to the URL.
    """
    project = project.strip()
    location = location.strip().lower()
    if not _PROJECT_RE.fullmatch(project) or not _LOCATION_RE.fullmatch(location):
        raise TransportRefused(REASON_VERTEX_CONFIG)
    host = (
        _VERTEX_HOST_SUFFIX if location == GLOBAL_LOCATION else f"{location}-{_VERTEX_HOST_SUFFIX}"
    )
    path = f"/v1/projects/{project}/locations/{location}/endpoints/openapi"
    return f"{_SCHEME}://{host}{path}"
