"""Offline transport. Never opens a socket and never reads the content."""

from __future__ import annotations

from typing import Final

FAKE_REPLY: Final = (
    "FAKE OFFLINE RESPONSE - synthetic placeholder only. No model was called and "
    "no network request was made. Replace this text with your own reviewed text "
    "before saving."
)


class FakeTransport:
    """Offline, deterministic."""

    def send(self, destination: str, content: str) -> str:
        _ = destination, content
        return FAKE_REPLY
