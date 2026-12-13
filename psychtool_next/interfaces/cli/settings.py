"""Runtime settings read from the environment (R4.10; ADR 0003, ADR 0022).

The profile defaults to ``fake`` and the transport to ``fake``. An unknown
profile or transport value falls back to the offline default, never to a
network transport. ``http`` and ``vertex`` must be chosen explicitly.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from psychtool_next.adapters.transports import TransportRefused, vertex_openapi_base_url
from psychtool_next.domain.profile_policy import (
    DEFAULT_PROFILE,
    DEFAULT_TRANSPORT,
    PROFILES,
)

ENV_PROFILE: Final = "PSYCHTOOL_PROFILE"
ENV_TRANSPORT: Final = "PSYCHTOOL_TRANSPORT"
ENV_BASE_URL: Final = "PSYCHTOOL_BASE_URL"
ENV_DB_PATH: Final = "PSYCHTOOL_DB_PATH"
ENV_MODEL: Final = "PSYCHTOOL_MODEL"
ENV_VERTEX_PROJECT: Final = "PSYCHTOOL_VERTEX_PROJECT"
ENV_VERTEX_LOCATION: Final = "PSYCHTOOL_VERTEX_LOCATION"
DEFAULT_DB_PATH: Final = Path("local-data") / "psychtool.db"
NETWORK_TRANSPORTS: Final = frozenset({"http", "vertex"})
# Destination used by the offline fake transport. It is a loopback URL, so the
# endpoint policy allows it for every profile; nothing is ever opened.
FAKE_DESTINATION: Final = "http://localhost/fake-transport"


@dataclass(frozen=True, slots=True)
class Settings:
    profile: str
    transport: str
    base_url: str
    db_path: Path
    model: str = ""

    @property
    def destination(self) -> str:
        """The endpoint a request would go to under these settings."""
        return FAKE_DESTINATION if self.transport == "fake" else self.base_url


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    source = os.environ if env is None else env
    profile = source.get(ENV_PROFILE, DEFAULT_PROFILE)
    if profile not in PROFILES:
        profile = DEFAULT_PROFILE
    explicit = source.get(ENV_TRANSPORT)
    if explicit in NETWORK_TRANSPORTS:
        transport = explicit
    elif explicit is None and profile == "vertex":
        transport = "vertex"
    else:
        transport = DEFAULT_TRANSPORT
    base_url = source.get(ENV_BASE_URL, "").strip()
    project = source.get(ENV_VERTEX_PROJECT, "").strip()
    location = source.get(ENV_VERTEX_LOCATION, "").strip()
    if transport == "vertex" and not base_url and project and location:
        try:
            base_url = vertex_openapi_base_url(project, location)
        except TransportRefused:
            base_url = ""  # stays empty; a send is then refused as not a Vertex endpoint
    raw_db = source.get(ENV_DB_PATH, "").strip()
    return Settings(
        profile=profile,
        transport=transport,
        base_url=base_url,
        db_path=Path(raw_db) if raw_db else DEFAULT_DB_PATH,
        model=source.get(ENV_MODEL, "").strip(),
    )
