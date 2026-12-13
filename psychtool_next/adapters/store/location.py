"""The one place that decides where the case database lives (ADR 0029).

The CLI and the server both call ``resolve_db_path``. ``PSYCHTOOL_DB_PATH``
overrides the default; a blank value counts as unset. The default sits under
the repository root, so it does not depend on the working directory, and its
file name differs from the legacy ``local-data/psychtool.db`` so the two systems
never open each other's file.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Final

ENV_DB_PATH: Final = "PSYCHTOOL_DB_PATH"
REPO_ROOT: Final = Path(__file__).resolve().parents[3]
DEFAULT_DB_PATH: Final = REPO_ROOT / "local-data" / "psychtool_next.db"


def resolve_db_path(env: Mapping[str, str] | None = None) -> Path:
    """``PSYCHTOOL_DB_PATH`` if set and not blank, else ``DEFAULT_DB_PATH``."""
    source = os.environ if env is None else env
    override = source.get(ENV_DB_PATH, "").strip()
    return Path(override) if override else DEFAULT_DB_PATH
