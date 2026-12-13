"""One default database path for the CLI and the server, and a store that refuses
files that are not its own (ADR 0029).

The legacy system keeps its data in ``local-data/psychtool.db`` with a different
schema (``PRAGMA user_version`` 9). Opening such a file with the rebuilt store
must not write to it, not even the journal-mode header byte.
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest
from psychtool_next.adapters.store import (
    DEFAULT_DB_PATH,
    CaseStore,
    NotACaseStoreError,
    SchemaTooNewError,
    resolve_db_path,
)
from psychtool_next.interfaces.cli.app import app
from psychtool_next.interfaces.cli.settings import load_settings
from psychtool_next.interfaces.server import ServerConfig, load_config
from tests.next.legacy_fixtures import MINIMAL_ROLLBACK, MINIMAL_WAL, copy_db
from typer.testing import CliRunner

_FIXED_MESSAGE = "file is not a psychtool_next case store"


@pytest.fixture(autouse=True)
def _no_db_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PSYCHTOOL_DB_PATH", raising=False)


def _snapshot(folder: Path) -> dict[str, str]:
    """Name and SHA-256 of every file in ``folder`` (main file, -wal and -shm alike)."""
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir())}


def _legacy_db(folder: Path, *, rollback_journal: bool) -> Path:
    """A copy of a committed synthetic legacy store (schema v9) named like the legacy file."""
    name = MINIMAL_ROLLBACK if rollback_journal else MINIMAL_WAL
    path = copy_db(name, folder, as_name="psychtool.db")
    raw = sqlite3.connect(path)
    try:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 9
        expected = "delete" if rollback_journal else "wal"
        # Opening to read the mode must not change it: the header already holds this mode.
        assert raw.execute("PRAGMA journal_mode").fetchone()[0] == expected
    finally:
        raw.close()
    return path


# --- one default path ---------------------------------------------------------------------


def test_cli_and_server_share_one_default_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)  # the default must not depend on the working directory
    cli_path = load_settings({}).db_path
    server_path = load_config({}).db_path
    assert cli_path == server_path == DEFAULT_DB_PATH == resolve_db_path({})
    assert ServerConfig().db_path == DEFAULT_DB_PATH
    assert cli_path.name == "psychtool_next.db"
    assert cli_path.parent.name == "local-data"
    assert cli_path.is_absolute()


def test_default_path_does_not_reuse_the_legacy_file_name() -> None:
    assert DEFAULT_DB_PATH.name != "psychtool.db"


def test_env_override_applies_to_cli_and_server(tmp_path: Path) -> None:
    env = {"PSYCHTOOL_DB_PATH": str(tmp_path / "chosen.db")}
    assert load_settings(env).db_path == tmp_path / "chosen.db"
    assert load_config(env).db_path == tmp_path / "chosen.db"


def test_blank_override_falls_back_to_the_shared_default() -> None:
    env = {"PSYCHTOOL_DB_PATH": "   "}
    assert load_settings(env).db_path == load_config(env).db_path == DEFAULT_DB_PATH


def test_process_environment_is_read_by_both(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("PSYCHTOOL_DB_PATH", str(tmp_path / "from-env.db"))
    assert load_settings().db_path == load_config().db_path == tmp_path / "from-env.db"


# --- refusing files that are not a psychtool_next store -------------------------------------


@pytest.mark.parametrize("rollback_journal", [False, True], ids=["wal", "rollback"])
def test_legacy_database_is_refused_and_left_byte_identical(
    tmp_path: Path, rollback_journal: bool
) -> None:
    legacy = _legacy_db(tmp_path, rollback_journal=rollback_journal)
    before = _snapshot(tmp_path)
    with pytest.raises(NotACaseStoreError) as caught:
        CaseStore(legacy)
    assert str(caught.value) == _FIXED_MESSAGE
    assert _snapshot(tmp_path) == before


def test_legacy_database_in_use_with_unflushed_wal_is_refused_without_writing(
    tmp_path: Path,
) -> None:
    path = copy_db(MINIMAL_WAL, tmp_path, as_name="psychtool.db")
    # A second legacy-style writer keeps its connection open, so the -wal file holds the new
    # pages (autocheckpoint off) and the main file does not contain them yet.
    legacy = sqlite3.connect(path)
    try:
        legacy.execute("PRAGMA wal_autocheckpoint = 0")
        legacy.execute("UPDATE cases SET synthetic_confirmed_at = '2026-01-05T08:00:00+00:00'")
        legacy.commit()
        wal = Path(f"{path}-wal")
        assert wal.stat().st_size > 0
        before = (path.read_bytes(), wal.read_bytes())
        with pytest.raises(NotACaseStoreError):
            CaseStore(path)
        assert (path.read_bytes(), wal.read_bytes()) == before
    finally:
        legacy.close()


def test_foreign_sqlite_file_is_refused_and_not_migrated(tmp_path: Path) -> None:
    foreign = tmp_path / "other.db"
    raw = sqlite3.connect(foreign)
    raw.execute("CREATE TABLE notes (body TEXT)")
    raw.execute("INSERT INTO notes VALUES ('secret-body')")
    raw.commit()
    raw.close()
    before = _snapshot(tmp_path)
    with pytest.raises(NotACaseStoreError) as caught:
        CaseStore(foreign)
    assert "secret-body" not in str(caught.value)
    assert _snapshot(tmp_path) == before


def test_non_sqlite_file_is_refused_and_left_byte_identical(tmp_path: Path) -> None:
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"this is not a database " * 40)
    before = _snapshot(tmp_path)
    with pytest.raises(NotACaseStoreError) as caught:
        CaseStore(junk)
    assert str(caught.value) == _FIXED_MESSAGE
    assert _snapshot(tmp_path) == before


def test_missing_and_empty_files_become_new_stores(tmp_path: Path) -> None:
    empty = tmp_path / "empty.db"
    empty.write_bytes(b"")
    for path in (tmp_path / "fresh.db", empty):
        with CaseStore(path) as store:
            store.create_case("alpha", "Alpha")
        with CaseStore(path) as store:
            assert store.get_case("alpha") is not None


def test_own_store_reopens_and_newer_own_store_keeps_its_specific_error(tmp_path: Path) -> None:
    path = tmp_path / "own.db"
    with CaseStore(path) as store:
        store.create_case("alpha", "Alpha")
    with CaseStore(path) as store:
        assert store.get_case("alpha") is not None
    raw = sqlite3.connect(path)
    raw.execute("PRAGMA user_version = 99")
    raw.close()
    with pytest.raises(SchemaTooNewError):
        CaseStore(path)


def test_cli_refuses_a_legacy_database_without_writing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    legacy = _legacy_db(tmp_path, rollback_journal=True)
    before = _snapshot(tmp_path)
    monkeypatch.setenv("PSYCHTOOL_DB_PATH", str(legacy))
    result = CliRunner().invoke(app, ["case", "list"])
    assert result.exit_code == 1
    assert _FIXED_MESSAGE in result.output
    assert str(legacy) not in result.output
    assert _snapshot(tmp_path) == before
