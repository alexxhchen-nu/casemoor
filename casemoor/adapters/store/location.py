"""The one place that decides where the case database lives (ADR 0029).

The CLI and the server both call ``resolve_db_path``. ``CASEMOOR_DB_PATH``
overrides the default; a blank value counts as unset. The default sits under
the repository root, so it does not depend on the working directory, and its
file name differs from the legacy default database file so the two systems
never open each other's file.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Final, TextIO

ENV_DB_PATH: Final = "CASEMOOR_DB_PATH"
REPO_ROOT: Final = Path(__file__).resolve().parents[3]
DEFAULT_DB_PATH: Final = REPO_ROOT / "local-data" / "casemoor.db"
# The default file name before the rename to Casemoor. Only the migration prompt and
# ``casemoor db migrate`` know it; nothing opens this file.
PREVIOUS_DB_NAME: Final = "psychtool_next.db"
# Fixed text: it names the two files and the command, never a path or file content.
PREVIOUS_STORE_MESSAGE: Final = (
    "notice: found local-data/psychtool_next.db but not local-data/casemoor.db. "
    "Casemoor now uses casemoor.db and starts with a new empty store; the old file "
    "was not opened or changed. To copy your data, run `casemoor db migrate` before "
    "anything else creates casemoor.db (the command refuses if casemoor.db exists)."
)


def resolve_db_path(env: Mapping[str, str] | None = None) -> Path:
    """``CASEMOOR_DB_PATH`` if set and not blank, else ``DEFAULT_DB_PATH``."""
    source = os.environ if env is None else env
    override = source.get(ENV_DB_PATH, "").strip()
    return Path(override) if override else DEFAULT_DB_PATH


def previous_db_path() -> Path:
    """The pre-rename default file, next to the current default."""
    return DEFAULT_DB_PATH.with_name(PREVIOUS_DB_NAME)


def detect_previous_store(env: Mapping[str, str] | None = None) -> bool:
    """True when only the default path is in use, it is missing and the old file exists.

    Looks at file existence only. It never opens, reads or touches the old file.
    A set ``CASEMOOR_DB_PATH`` means the user chose a file, so there is nothing to suggest.
    """
    source = os.environ if env is None else env
    if source.get(ENV_DB_PATH, "").strip():
        return False
    return not DEFAULT_DB_PATH.exists() and previous_db_path().is_file()


def announce_previous_store(
    env: Mapping[str, str] | None = None, stream: TextIO | None = None
) -> bool:
    """Write the fixed migration message to ``stream`` (stderr) when it applies."""
    if not detect_previous_store(env):
        return False
    out = sys.stderr if stream is None else stream
    out.write(PREVIOUS_STORE_MESSAGE + "\n")
    return True
