"""Copy a case database to a new file and verify the copy (rename R5.3, R5.4).

``migrate_store`` never changes or deletes the source. The source is opened read-only
(``read_only_uri``), copied with SQLite's backup API into a temporary file in the target
directory, checked, flushed to disk and only then renamed to the target. A target that
already exists is refused before anything is written. On any failure the temporary file
is removed. Messages are fixed strings: no path, no file content.
"""

from __future__ import annotations

import contextlib
import os
import sqlite3
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from casemoor.adapters.store.errors import StoreError
from casemoor.adapters.store.schema import check_store_file, current_version, read_only_uri

_TEMP_PREFIX: Final = ".casemoor-migrate-"
_SIDECARS: Final = ("", "-journal", "-wal", "-shm")


class MigrationError(StoreError):
    """The migration did not happen. ``reason`` is a fixed code, ``str(error)`` a fixed text."""

    reason = "migration_failed"


class SourceMissingError(MigrationError):
    reason = "source_missing"


class TargetExistsError(MigrationError):
    reason = "target_exists"


class VerifyFailedError(MigrationError):
    reason = "verify_failed"


class CopyFailedError(MigrationError):
    reason = "copy_failed"


@dataclass(frozen=True, slots=True)
class MigrationResult:
    schema_version: int
    row_counts: dict[str, int]

    @property
    def total_rows(self) -> int:
        return sum(self.row_counts.values())


def migrate_store(source: str | Path, target: str | Path) -> MigrationResult:
    """Copy ``source`` to ``target`` and verify it. Raise ``StoreError`` and leave no target."""
    src = Path(source)
    dst = Path(target)
    if not src.is_file() or src.stat().st_size == 0:
        raise SourceMissingError("source file is missing or empty")
    _refuse_if_target_exists(dst)
    check_store_file(src)  # NotACaseStoreError or SchemaTooNewError, fixed messages
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=_TEMP_PREFIX, suffix=".tmp", dir=dst.parent)
    os.close(fd)
    temp = Path(temp_name)
    try:
        result = _copy_and_verify(src, temp)
        _flush_to_disk(temp)
        _refuse_if_target_exists(dst)  # checked again right before the rename
        os.replace(temp, dst)
    except (sqlite3.Error, OSError):
        _discard(temp)
        raise CopyFailedError("the copy could not be completed; nothing was written") from None
    except BaseException:
        _discard(temp)
        raise
    _flush_directory(dst.parent)
    return result


def _refuse_if_target_exists(target: Path) -> None:
    if os.path.lexists(target):
        raise TargetExistsError("target file already exists; nothing was written")


def _copy_and_verify(src: Path, temp: Path) -> MigrationResult:
    uri = read_only_uri(src)
    source = sqlite3.connect(uri, uri=True, timeout=5)
    try:
        before = _fingerprint(source)
        copy = sqlite3.connect(temp)
        try:
            _copy_pages(source, copy)
            copy.execute("PRAGMA journal_mode = DELETE")  # leave no -wal or -shm beside the copy
        finally:
            copy.close()
    finally:
        source.close()
    check_store_file(temp)
    verify = sqlite3.connect(read_only_uri(temp), uri=True, timeout=5)
    try:
        after = _fingerprint(verify)
    finally:
        verify.close()
    if after != before:
        raise VerifyFailedError("the copy does not match the source; nothing was written")
    version, counts = after
    return MigrationResult(schema_version=version, row_counts=counts)


def _copy_pages(source: sqlite3.Connection, copy: sqlite3.Connection) -> None:
    """The one place that copies data. Tests replace it to simulate a failing copy."""
    source.backup(copy)


def _fingerprint(conn: sqlite3.Connection) -> tuple[int, dict[str, int]]:
    """``PRAGMA user_version`` and the row count of every table, by table name."""
    names = [
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            " ORDER BY name"
        )
    ]
    counts: dict[str, int] = {}
    for name in names:
        quoted = '"' + name.replace('"', '""') + '"'
        counts[name] = int(conn.execute(f"SELECT count(*) FROM {quoted}").fetchone()[0])  # noqa: S608
    return current_version(conn), counts


def _flush_to_disk(path: Path) -> None:
    with path.open("rb+") as handle:
        os.fsync(handle.fileno())


def _flush_directory(folder: Path) -> None:
    """Make the rename durable where the platform allows it (not on Windows)."""
    if os.name == "nt":
        return
    try:
        fd = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _discard(temp: Path) -> None:
    for suffix in _SIDECARS:
        with contextlib.suppress(OSError):
            Path(str(temp) + suffix).unlink(missing_ok=True)
