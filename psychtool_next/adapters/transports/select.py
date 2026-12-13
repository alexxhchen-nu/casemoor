"""Choose a transport by name, and check it is ready before the egress machine claims a send.

``preflight`` matters because the egress machine turns any error raised inside
``send`` into ``uncertain``. A refusal found before the claim leaves the request
approved and nothing is sent.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from psychtool_next.adapters.transports.fake import FakeTransport
from psychtool_next.adapters.transports.http import HttpTransport
from psychtool_next.adapters.transports.vertex import VertexTransport
from psychtool_next.domain.egress import Transport


@runtime_checkable
class ReadyCheck(Protocol):
    def check_ready(self, destination: str) -> None: ...


class UnknownTransport(ValueError):
    """The transport name is not one this package builds."""


def build_transport(name: str, *, profile: str, api_key: str | None = None) -> Transport:
    """Build the named transport. Nothing is connected or read at this point."""
    if name == "fake":
        return FakeTransport()
    if name == "http":
        return HttpTransport(api_key, profile=profile)
    if name == "vertex":
        return VertexTransport(profile=profile)
    raise UnknownTransport(name)


def preflight(transport: Transport, destination: str) -> None:
    """Run the transport's own readiness check, if it has one. Raises ``TransportRefused``."""
    if isinstance(transport, ReadyCheck):
        transport.check_ready(destination)
