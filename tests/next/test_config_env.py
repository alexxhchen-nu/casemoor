"""Old PSYCHTOOL_ variables warn and are never applied (rename R4.2, R4.3)."""

from __future__ import annotations

from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from casemoor.config_env import WARNING_TEMPLATE, old_env_names, warn_old_env
from casemoor.interfaces.cli.app import app
from casemoor.interfaces.cli.settings import load_settings
from casemoor.interfaces.server import load_config
from casemoor.interfaces.server import main as server_main

SECRET = "s3cret-value-1234"


def _warning(old: str, new: str) -> str:
    return WARNING_TEMPLATE.format(old=old, new=new)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import os

    for name in list(os.environ):
        if name.upper().startswith(("PSYCHTOOL_", "CASEMOOR_")):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CASEMOOR_DB_PATH", str(tmp_path / "cases.db"))


def test_old_names_are_listed_with_replacements_sorted() -> None:
    env = {"PSYCHTOOL_PORT": "1", "PSYCHTOOL_API_KEY": SECRET, "CASEMOOR_HOST": "x", "OTHER": "y"}
    assert old_env_names(env) == [
        ("PSYCHTOOL_API_KEY", "CASEMOOR_API_KEY"),
        ("PSYCHTOOL_PORT", "CASEMOOR_PORT"),
    ]


def test_odd_or_empty_names_are_skipped() -> None:
    env = {"PSYCHTOOL_": "1", "PSYCHTOOL_A-B": "2", "PSYCHTOOL_X Y": "3", "PSYCHTOOLX": "4"}
    assert old_env_names(env) == []


def test_warning_is_fixed_text_and_never_contains_the_value() -> None:
    out = StringIO()
    count = warn_old_env({"PSYCHTOOL_API_KEY": SECRET}, out)
    assert count == 1
    assert out.getvalue() == _warning("PSYCHTOOL_API_KEY", "CASEMOOR_API_KEY") + "\n"
    assert SECRET not in out.getvalue()


def test_no_warning_when_no_old_variable_is_set() -> None:
    out = StringIO()
    assert warn_old_env({"CASEMOOR_PROFILE": "fake"}, out) == 0
    assert out.getvalue() == ""


def test_old_values_are_not_applied_to_settings_or_server_config(tmp_path: Path) -> None:
    env = {
        "PSYCHTOOL_PROFILE": "vertex",
        "PSYCHTOOL_TRANSPORT": "http",
        "PSYCHTOOL_DB_PATH": str(tmp_path / "old.db"),
        "PSYCHTOOL_API_KEY": SECRET,
    }
    settings = load_settings(env)
    assert settings.profile == "fake"
    assert settings.db_path.name != "old.db"
    config = load_config(env)
    assert config.db_path.name != "old.db"
    assert SECRET not in repr(config)


def test_cli_warns_on_stderr_and_keeps_profile_fake(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PSYCHTOOL_PROFILE", "vertex")
    monkeypatch.setenv("PSYCHTOOL_API_KEY", SECRET)
    result = CliRunner().invoke(app, ["--no-dash"])
    assert result.exit_code == 0
    assert _warning("PSYCHTOOL_PROFILE", "CASEMOOR_PROFILE") in result.stderr
    assert _warning("PSYCHTOOL_API_KEY", "CASEMOOR_API_KEY") in result.stderr
    assert SECRET not in result.stdout + result.stderr
    assert "data_tier: synthetic" in result.stdout
    assert load_settings().profile == "fake"


def test_cli_subcommand_warns_too(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PSYCHTOOL_MODEL", SECRET)
    result = CliRunner().invoke(app, ["case", "list"])
    assert _warning("PSYCHTOOL_MODEL", "CASEMOOR_MODEL") in result.stderr
    assert SECRET not in result.stdout + result.stderr


def test_cli_is_silent_without_old_variables() -> None:
    result = CliRunner().invoke(app, ["--no-dash"])
    assert result.exit_code == 0
    assert result.stderr == ""


def test_server_main_warns_and_ignores_old_host_and_port(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    captured: dict[str, Any] = {}

    def fake_run(_app: object, **kwargs: Any) -> None:
        captured.update(kwargs)

    monkeypatch.setattr(server_main.uvicorn, "run", fake_run)
    monkeypatch.setenv("PSYCHTOOL_HOST", "0.0.0.0")  # noqa: S104 - proves the old value is ignored
    monkeypatch.setenv("PSYCHTOOL_PORT", "9")
    server_main.main()
    err = capsys.readouterr().err
    assert _warning("PSYCHTOOL_HOST", "CASEMOOR_HOST") in err
    assert _warning("PSYCHTOOL_PORT", "CASEMOOR_PORT") in err
    assert "0.0.0.0" not in err  # noqa: S104
    assert captured["host"] == "127.0.0.1"
    assert captured["port"] != 9
