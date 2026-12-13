"""Default database ``casemoor.db``, the migration prompt and ``casemoor db migrate``
(casemoor-rename R5.1 to R5.4).

Every test points the default path at a temporary folder, so none touches ``local-data``.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from casemoor.adapters.store import CaseStore, location
from casemoor.adapters.store import db_migrate as db_migrate_module
from casemoor.adapters.store.db_migrate import migrate_store
from casemoor.interfaces.cli.app import app
from casemoor.interfaces.server import main as server_main
from tests.next.legacy_fixtures import MINIMAL_ROLLBACK, copy_db
from typer.testing import CliRunner

_PREVIOUS = "psychtool_next.db"
_NOT_A_STORE = "file is not a casemoor case store"
_TARGET_EXISTS = "target file already exists; nothing was written"
_SENTINEL = "sentinel-case-name-7731"


@pytest.fixture
def data_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """A temporary ``local-data`` that the default path points into."""
    folder = tmp_path / "local-data"
    folder.mkdir()
    monkeypatch.setattr(location, "DEFAULT_DB_PATH", folder / "casemoor.db")
    monkeypatch.delenv("CASEMOOR_DB_PATH", raising=False)
    return folder


def _make_store(path: Path, cases: int = 3) -> Path:
    with CaseStore(path) as store:
        for index in range(cases):
            store.create_case(f"case-{index}", f"{_SENTINEL}-{index}")
    return path


def _state(path: Path) -> tuple[str, int]:
    return hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns


def _names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())


def _counts(path: Path) -> dict[str, int]:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)
    try:
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        return {
            t: conn.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]  # noqa: S608
            for t in tables
        }
    finally:
        conn.close()


# --- default path ---------------------------------------------------------------------------


def test_default_path_is_casemoor_db_under_local_data() -> None:
    assert location.DEFAULT_DB_PATH == location.REPO_ROOT / "local-data" / "casemoor.db"
    assert location.resolve_db_path({}) == location.DEFAULT_DB_PATH


def test_env_override_wins_over_the_default(
    data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chosen = tmp_path / "chosen.db"
    monkeypatch.setenv("CASEMOOR_DB_PATH", str(chosen))
    assert location.resolve_db_path() == chosen


# --- the prompt -------------------------------------------------------------------------------


def test_detect_is_true_only_when_default_missing_and_old_file_present(data_dir: Path) -> None:
    assert location.detect_previous_store({}) is False  # neither file
    _make_store(data_dir / _PREVIOUS)
    assert location.detect_previous_store({}) is True  # old file only
    _make_store(data_dir / "casemoor.db")
    assert location.detect_previous_store({}) is False  # both files


def test_detect_is_false_when_the_user_chose_a_path(data_dir: Path, tmp_path: Path) -> None:
    _make_store(data_dir / _PREVIOUS)
    assert location.detect_previous_store({"CASEMOOR_DB_PATH": str(tmp_path / "x.db")}) is False
    assert location.detect_previous_store({"CASEMOOR_DB_PATH": "  "}) is True


def test_cli_shows_the_fixed_message_and_does_not_touch_the_old_file(data_dir: Path) -> None:
    old = _make_store(data_dir / _PREVIOUS)
    before_state, before_names = _state(old), _names(data_dir)
    result = CliRunner().invoke(app, ["case", "list"])
    assert result.exit_code == 0
    assert location.PREVIOUS_STORE_MESSAGE in result.stderr
    assert "psychtool_next.db" in result.stderr
    assert "casemoor.db" in result.stderr
    assert "casemoor db migrate" in result.stderr
    assert _SENTINEL not in result.stdout + result.stderr  # no file content
    assert str(data_dir) not in result.stdout + result.stderr  # no path
    assert _state(old) == before_state
    # The new empty store was created; the old file has no -wal/-shm siblings.
    assert _names(data_dir) == sorted([_PREVIOUS, "casemoor.db"])
    assert before_names == [_PREVIOUS]


def test_cli_does_not_open_the_old_file_at_all(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = _make_store(data_dir / _PREVIOUS)
    opened: list[str] = []
    real_connect = sqlite3.connect

    def spy(database: Any, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        opened.append(str(database))
        return real_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", spy)
    CliRunner().invoke(app, ["case", "list"])
    assert opened  # the new store was opened
    assert not any(_PREVIOUS in name for name in opened)
    assert old.exists()


def test_cli_prompt_is_not_shown_without_an_old_file(data_dir: Path) -> None:
    result = CliRunner().invoke(app, ["case", "list"])
    assert result.exit_code == 0
    assert result.stderr == ""


def test_cli_prompt_is_not_shown_once_the_new_file_exists(data_dir: Path) -> None:
    _make_store(data_dir / _PREVIOUS)
    _make_store(data_dir / "casemoor.db")
    result = CliRunner().invoke(app, ["case", "list"])
    assert result.stderr == ""


def test_cli_prompt_is_not_shown_when_casemoor_db_path_is_set(
    data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = _make_store(data_dir / _PREVIOUS)
    before = _state(old)
    monkeypatch.setenv("CASEMOOR_DB_PATH", str(tmp_path / "elsewhere.db"))
    result = CliRunner().invoke(app, ["case", "list"])
    assert result.exit_code == 0
    assert result.stderr == ""
    assert _state(old) == before


def test_server_main_shows_the_fixed_message_and_does_not_touch_the_old_file(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    old = _make_store(data_dir / _PREVIOUS)
    before = _state(old)
    monkeypatch.setattr(server_main.uvicorn, "run", lambda *_a, **_k: None)
    server_main.main()
    err = capsys.readouterr().err
    assert location.PREVIOUS_STORE_MESSAGE in err
    assert _state(old) == before
    assert not (data_dir / f"{_PREVIOUS}-wal").exists()
    assert not (data_dir / f"{_PREVIOUS}-shm").exists()


def test_server_main_shows_no_message_when_the_path_is_set(
    data_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _make_store(data_dir / _PREVIOUS)
    monkeypatch.setenv("CASEMOOR_DB_PATH", str(tmp_path / "elsewhere.db"))
    monkeypatch.setattr(server_main.uvicorn, "run", lambda *_a, **_k: None)
    server_main.main()
    assert location.PREVIOUS_STORE_MESSAGE not in capsys.readouterr().err


# --- casemoor db migrate ----------------------------------------------------------------------


def test_migrate_copies_verifies_and_leaves_the_source_alone(data_dir: Path) -> None:
    old = _make_store(data_dir / _PREVIOUS, cases=4)
    before_state, before_names = _state(old), _names(data_dir)
    result = CliRunner().invoke(app, ["db", "migrate"])
    assert result.exit_code == 0, result.stderr
    assert "migrated" in result.stdout
    assert location.PREVIOUS_STORE_MESSAGE not in result.stderr  # the db command is the answer
    new = data_dir / "casemoor.db"
    assert _counts(new) == _counts(old)
    assert _counts(new)["cases"] == 4
    assert _state(old) == before_state
    assert _names(data_dir) == sorted([*before_names, "casemoor.db"])  # no temp, no sidecars
    with CaseStore(new) as store:
        assert [c.id for c in store.list_cases()] == [f"case-{i}" for i in range(4)]


def test_migrate_json_output_reports_the_counts(data_dir: Path, tmp_path: Path) -> None:
    old = _make_store(tmp_path / "old.db", cases=2)
    target = tmp_path / "out" / "new.db"
    result = CliRunner().invoke(
        app, ["db", "migrate", "--from", str(old), "--to", str(target), "--json"]
    )
    assert result.exit_code == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["migrated"] is True
    assert payload["row_counts"]["cases"] == 2
    assert payload["rows"] == sum(payload["row_counts"].values())
    assert payload["tables"] == len(payload["row_counts"])
    assert target.is_file()


def test_migrate_reads_pages_that_are_only_in_the_wal(tmp_path: Path) -> None:
    old = _make_store(tmp_path / "old.db", cases=1)
    writer = sqlite3.connect(old)
    try:
        writer.execute("PRAGMA wal_autocheckpoint = 0")
        writer.execute("INSERT INTO cases (id, name, created_at) VALUES ('wal-only', 'n', 't')")
        writer.commit()
        wal = Path(f"{old}-wal")
        assert wal.stat().st_size > 0
        before = (old.read_bytes(), wal.read_bytes())
        target = tmp_path / "new.db"
        result = migrate_store(old, target)
        assert result.row_counts["cases"] == 2
        assert (old.read_bytes(), wal.read_bytes()) == before
    finally:
        writer.close()
    assert _counts(target)["cases"] == 2


def test_migrate_refuses_an_existing_target_and_writes_nothing(data_dir: Path) -> None:
    old = _make_store(data_dir / _PREVIOUS)
    existing = _make_store(data_dir / "casemoor.db", cases=1)
    before_names = _names(data_dir)
    old_before, existing_before = _state(old), _state(existing)
    result = CliRunner().invoke(app, ["db", "migrate"])
    assert result.exit_code == 1
    assert _TARGET_EXISTS in result.stderr
    assert _names(data_dir) == before_names
    assert _state(old) == old_before
    assert _state(existing) == existing_before


def test_migrate_json_error_for_an_existing_target(tmp_path: Path) -> None:
    old = _make_store(tmp_path / "old.db")
    target = _make_store(tmp_path / "new.db", cases=1)
    result = CliRunner().invoke(
        app, ["db", "migrate", "--from", str(old), "--to", str(target), "--json"]
    )
    assert result.exit_code == 1
    assert json.loads(result.stdout) == {
        "error": {"reason": "target_exists", "message": _TARGET_EXISTS}
    }


def test_migrate_refuses_a_file_that_is_not_a_casemoor_store(tmp_path: Path) -> None:
    legacy = copy_db(MINIMAL_ROLLBACK, tmp_path, as_name="legacy.db")
    foreign = tmp_path / "foreign.db"
    raw = sqlite3.connect(foreign)
    raw.execute("CREATE TABLE notes (body TEXT)")
    raw.execute("INSERT INTO notes VALUES ('secret-body')")
    raw.commit()
    raw.close()
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"not a database " * 50)
    for source in (legacy, foreign, junk):
        before = _state(source)
        before_names = _names(tmp_path)
        result = CliRunner().invoke(
            app, ["db", "migrate", "--from", str(source), "--to", str(tmp_path / "new.db")]
        )
        assert result.exit_code == 1, source.name
        assert _NOT_A_STORE in result.stderr
        assert "secret-body" not in result.stdout + result.stderr
        assert _state(source) == before
        assert _names(tmp_path) == before_names
        assert not (tmp_path / "new.db").exists()


def test_migrate_refuses_a_missing_or_empty_source(tmp_path: Path) -> None:
    empty = tmp_path / "empty.db"
    empty.write_bytes(b"")
    for source in (tmp_path / "missing.db", empty):
        result = CliRunner().invoke(
            app, ["db", "migrate", "--from", str(source), "--to", str(tmp_path / "new.db")]
        )
        assert result.exit_code == 1
        assert "source file is missing or empty" in result.stderr
    assert not (tmp_path / "new.db").exists()
    assert _names(tmp_path) == ["empty.db"]


def test_the_source_connection_cannot_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = _make_store(tmp_path / "old.db")
    before = _state(old)
    real_copy = db_migrate_module._copy_pages
    attempts: list[str] = []

    def probe(source: sqlite3.Connection, copy: sqlite3.Connection) -> None:
        try:
            source.execute("INSERT INTO cases (id, name, created_at) VALUES ('x', 'x', 'x')")
            source.commit()
            attempts.append("wrote")
        except sqlite3.OperationalError:
            attempts.append("refused")
        real_copy(source, copy)

    monkeypatch.setattr(db_migrate_module, "_copy_pages", probe)
    migrate_store(old, tmp_path / "new.db")
    assert attempts == ["refused"]
    assert _state(old) == before
    assert _counts(tmp_path / "new.db")["cases"] == 3


def test_failed_copy_leaves_no_target_and_no_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = _make_store(tmp_path / "old.db")
    before = _state(old)
    out = tmp_path / "out"
    out.mkdir()

    def broken(_source: sqlite3.Connection, copy: sqlite3.Connection) -> None:
        copy.execute("CREATE TABLE half_written (x)")
        copy.commit()
        raise sqlite3.OperationalError("disk I/O error with sentinel-detail")

    monkeypatch.setattr(db_migrate_module, "_copy_pages", broken)
    result = CliRunner().invoke(
        app, ["db", "migrate", "--from", str(old), "--to", str(out / "new.db")]
    )
    assert result.exit_code == 1
    assert "nothing was written" in result.stderr
    assert "sentinel-detail" not in result.stdout + result.stderr
    assert list(out.iterdir()) == []
    assert _state(old) == before
    assert _names(tmp_path) == ["old.db", "out"]


def test_copy_that_does_not_match_the_source_is_discarded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = _make_store(tmp_path / "old.db", cases=3)
    before = _state(old)
    out = tmp_path / "out"
    out.mkdir()
    real_copy = db_migrate_module._copy_pages

    def lossy(source: sqlite3.Connection, copy: sqlite3.Connection) -> None:
        real_copy(source, copy)
        copy.execute("DELETE FROM cases WHERE id = 'case-0'")
        copy.commit()

    monkeypatch.setattr(db_migrate_module, "_copy_pages", lossy)
    result = CliRunner().invoke(
        app, ["db", "migrate", "--from", str(old), "--to", str(out / "new.db")]
    )
    assert result.exit_code == 1
    assert "does not match" in result.stderr
    assert list(out.iterdir()) == []
    assert _state(old) == before


def test_failure_at_the_final_rename_cleans_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = _make_store(tmp_path / "old.db")
    out = tmp_path / "out"
    out.mkdir()

    def refuse_rename(*_a: object, **_k: object) -> None:
        raise PermissionError("sentinel-detail")

    monkeypatch.setattr(os, "replace", refuse_rename)
    result = CliRunner().invoke(
        app, ["db", "migrate", "--from", str(old), "--to", str(out / "new.db")]
    )
    assert result.exit_code == 1
    assert list(out.iterdir()) == []
