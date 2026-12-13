"""Warn about environment variables from before the rename to Casemoor (rename R4.2, R4.3).

Settings now use the ``CASEMOOR_`` prefix. A variable with the old ``PSYCHTOOL_``
prefix is never read, so it can not change behaviour. The CLI and the server call
``warn_old_env`` at startup so a person who still sets one learns that it has no
effect. The warning text is fixed and names only the variable and its replacement.
It never contains the value, which can be a secret such as a token.

Standard library only, so every layer may import it.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Mapping
from typing import Final, TextIO

OLD_PREFIX: Final = "PSYCHTOOL_"
NEW_PREFIX: Final = "CASEMOOR_"
_NAME: Final = re.compile(r"[A-Za-z0-9_]+")
WARNING_TEMPLATE: Final = (
    "warning: {old} is no longer read and its value was ignored; use {new} instead."
)


def old_env_names(env: Mapping[str, str] | None = None) -> list[tuple[str, str]]:
    """Return ``(old, new)`` name pairs for each set old-prefix variable, sorted by name.

    Names are upper-cased (Windows keeps them case-insensitive). A name with any
    character outside ``A-Z``, ``0-9`` and ``_`` is skipped, so a fixed message
    never has to echo unusual text. Only names are inspected, never values.
    """
    source = os.environ if env is None else env
    pairs: set[tuple[str, str]] = set()
    for name in source:
        upper = name.upper()
        if upper.startswith(OLD_PREFIX) and len(upper) > len(OLD_PREFIX) and _NAME.fullmatch(upper):
            pairs.add((upper, NEW_PREFIX + upper[len(OLD_PREFIX) :]))
    return sorted(pairs)


def warn_old_env(env: Mapping[str, str] | None = None, stream: TextIO | None = None) -> int:
    """Write one fixed warning per set old variable to ``stream`` (stderr). Return the count."""
    out = sys.stderr if stream is None else stream
    pairs = old_env_names(env)
    for old, new in pairs:
        out.write(WARNING_TEMPLATE.format(old=old, new=new) + "\n")
    return len(pairs)
