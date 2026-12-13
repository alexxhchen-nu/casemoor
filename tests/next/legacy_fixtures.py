"""Access to the committed synthetic legacy-store fixtures (``tests/fixtures/legacy_store``).

Tests never open the committed files in place: SQLite may write ``-wal``/``-shm`` files or
change header bytes. Every use goes through a copy in the test's ``tmp_path``. A session
guard in ``conftest.py`` asserts that the committed bytes are unchanged at the end.
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

LEGACY_STORE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "legacy_store"
RICH_WAL = "rich_wal.db"
MINIMAL_WAL = "minimal_wal.db"
MINIMAL_ROLLBACK = "minimal_rollback.db"
JSON_WORKSPACE = "json_workspace"


def copy_db(name: str, folder: Path, *, as_name: str | None = None) -> Path:
    """Copy one committed SQLite fixture into ``folder`` and return the copy's path."""
    source = LEGACY_STORE_DIR / name
    assert source.is_file(), source
    target = folder / (as_name or name)
    shutil.copyfile(source, target)
    return target


def copy_workspace(folder: Path, *, as_name: str = "ws") -> Path:
    """Copy the committed JSON workspace into ``folder`` and return the copy's path."""
    source = LEGACY_STORE_DIR / JSON_WORKSPACE
    assert source.is_dir(), source
    target = folder / as_name
    shutil.copytree(source, target)
    return target


def fingerprint() -> dict[str, str]:
    """Relative path and SHA-256 of every committed fixture file, ``generate.py`` excluded."""
    return {
        p.relative_to(LEGACY_STORE_DIR).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(LEGACY_STORE_DIR.rglob("*"))
        if p.is_file() and p.name not in {"generate.py", "README.md"} and "__pycache__" not in p.parts
    }
