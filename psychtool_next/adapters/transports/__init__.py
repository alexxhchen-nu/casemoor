"""Model transports: ``fake`` (offline), ``http`` (loopback only) and ``vertex`` (ADR 0022).

All implement the domain ``Transport`` protocol: ``send(destination, content)``
where ``content`` is the approved, stored payload and the return value is the
reply text. Each network transport calls ``ProfilePolicy.check`` before it
builds a request or a client. A timeout or any ambiguous result raises
``DeliveryUncertainError``, which the egress machine records as ``uncertain``.
"""

from __future__ import annotations

from psychtool_next.adapters.transports.client import (
    HTTP_TIMEOUT_SECONDS,
    MAX_REPLY_BYTES,
    HttpClient,
    UrllibClient,
)
from psychtool_next.adapters.transports.endpoints import (
    is_ai_studio_endpoint,
    is_vertex_endpoint,
    vertex_openapi_base_url,
)
from psychtool_next.adapters.transports.errors import TransportRefused
from psychtool_next.adapters.transports.fake import FAKE_REPLY, FakeTransport
from psychtool_next.adapters.transports.http import HttpTransport
from psychtool_next.adapters.transports.select import (
    UnknownTransport,
    build_transport,
    preflight,
)
from psychtool_next.adapters.transports.vertex import (
    ENV_VERTEX_ACCESS_TOKEN,
    VertexTransport,
)

__all__ = [
    "ENV_VERTEX_ACCESS_TOKEN",
    "FAKE_REPLY",
    "HTTP_TIMEOUT_SECONDS",
    "MAX_REPLY_BYTES",
    "FakeTransport",
    "HttpClient",
    "HttpTransport",
    "TransportRefused",
    "UnknownTransport",
    "UrllibClient",
    "VertexTransport",
    "build_transport",
    "is_ai_studio_endpoint",
    "is_vertex_endpoint",
    "preflight",
    "vertex_openapi_base_url",
]
