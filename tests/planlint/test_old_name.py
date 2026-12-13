"""Examples for the old-name planlint rule (rename requirement 4.9)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from tools.planlint.cli import collect, list_tracked
from tools.planlint.old_name import (
    ALLOWLIST,
    RULE_OLD_NAME,
    check_old_name,
    check_old_names,
    collect_old_names,
)

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "token",
    [
        "psychtool",
        "Psychtool",
        "PSYCHTOOL",
        "psych-tools",
        "psych_tool",
        "psychtool_next",
        "PsychTool",
    ],
)
def test_every_old_name_variant_is_flagged_in_a_plain_file(token: str) -> None:
    findings = check_old_name("README.md", f"ok\nsee {token} here\n")
    assert [(f.line, f.rule) for f in findings] == [(2, RULE_OLD_NAME)]
    assert findings[0].render() == "README.md:2: old-name"


@pytest.mark.parametrize(
    "text", ["casemoor", "Casemoor CASEMOOR casemoor-server", "psych tool", ""]
)
def test_new_name_and_unrelated_text_are_not_flagged(text: str) -> None:
    assert check_old_name("README.md", text) == []


@pytest.mark.parametrize(
    "path",
    [
        "docs/adr/0001-anything.md",
        "docs/adr/0029-anything.md",
        "docs/adr/0030-rename-to-casemoor.md",
        "docs/archive/specs/0001-x.md",
        "WORKLOG.md",
        "tests/fixtures/oracle/redact-x.json",
        "tests/fixtures/legacy_store/README.md",
        ".importlinter",
        "tools/planlint/legacy_imports.py",
        "tests/planlint/test_legacy_imports.py",
        "tests/next/test_import_contracts.py",
        "tools/planlint/old_name.py",
        "tests/planlint/test_old_name.py",
        ".kiro/specs/psychtool-redesign/tasks.md",
        "tools/planlint/baseline.txt",
    ],
)
def test_whole_file_allowance_lets_any_old_name_stand(path: str) -> None:
    assert check_old_name(path, "import psychtool_next\nPSYCHTOOL_X\n") == []


def test_adr_after_the_rename_is_not_allowed() -> None:
    assert check_old_name("docs/adr/0031-later.md", "psychtool\n") != []
    assert check_old_name("docs/adr/0030-other.md", "psychtool\n") != []


@pytest.mark.parametrize(
    "path",
    [
        "casemoor/adapters/store/location.py",
        "casemoor/interfaces/cli/db_cmd.py",
        "tests/next/test_db_location.py",
        "tests/next/test_db_migrate.py",
    ],
)
def test_database_files_allow_only_the_previous_file_name(path: str) -> None:
    assert check_old_name(path, 'NAME = "psychtool_next.db"\n') == []
    assert [f.line for f in check_old_name(path, "x = 1\nimport psychtool_next\n")] == [2]
    assert [f.line for f in check_old_name(path, "from psychtool_next import db\n")] == [1]
    # The allowed literal does not hide a second old name on the same line.
    assert [f.line for f in check_old_name(path, "psychtool_next.db psychtool\n")] == [1]
    assert [f.line for f in check_old_name(path, "PSYCHTOOL_X\n")] == [1]


def test_location_test_also_allows_the_pre_rebuild_db_name_only_there() -> None:
    line = 'as_name="psychtool.db"\n'
    assert check_old_name("tests/next/test_db_location.py", line) == []
    assert check_old_name("casemoor/adapters/store/location.py", line) != []


@pytest.mark.parametrize("path", ["casemoor/config_env.py", "tests/next/test_config_env.py"])
def test_env_files_allow_only_the_old_prefix(path: str) -> None:
    assert check_old_name(path, 'OLD = "PSYCHTOOL_"\nenv = {"PSYCHTOOL_PORT": "1"}\n') == []
    assert [f.line for f in check_old_name(path, "x = 1\nimport psychtool\n")] == [2]
    assert [f.line for f in check_old_name(path, "psychtool_next.db\n")] == [1]
    assert [f.line for f in check_old_name(path, "PSYCHTOOL_A and psychtool\n")] == [1]


def test_near_miss_prefix_is_allowed_only_in_the_env_test() -> None:
    assert check_old_name("tests/next/test_config_env.py", '{"PSYCHTOOLX": "4"}\n') == []
    assert check_old_name("casemoor/config_env.py", '{"PSYCHTOOLX": "4"}\n') != []


@pytest.mark.parametrize("path", ["AGENTS.md", "HANDOFF.md"])
def test_remote_slug_is_allowed_but_other_old_names_are_not(path: str) -> None:
    ok = "`origin` points to `alexxhchen-nu/psychtool`.\n"
    assert check_old_name(path, ok) == []
    assert [f.line for f in check_old_name(path, ok + "Psychtool is great\n")] == [2]
    assert [f.line for f in check_old_name(path, "alexxhchen-nu/psychtool and psychtool\n")] == [1]


def test_spec_id_is_allowed_in_handoff_only() -> None:
    line = "the `psychtool-redesign` spec\n"
    assert check_old_name("HANDOFF.md", line) == []
    assert check_old_name("AGENTS.md", line) != []


def test_check_old_names_orders_by_path_then_line() -> None:
    files = {"b.md": "psychtool\n", "a.md": "x\npsychtool\npsychtool\n"}
    assert [(f.path, f.line) for f in check_old_names(files)] == [
        ("a.md", 2),
        ("a.md", 3),
        ("b.md", 1),
    ]


def test_allowlist_entries_each_carry_a_reason() -> None:
    assert all(entry.reason.strip() for entry in ALLOWLIST)
    assert len({entry.pattern for entry in ALLOWLIST}) == len(ALLOWLIST)


def test_collect_skips_binary_non_utf8_and_missing_files(tmp_path: Path) -> None:
    (tmp_path / "text.md").write_text("psychtool\n", encoding="utf-8")
    (tmp_path / "bin.dat").write_bytes(b"psychtool\0\x01")
    (tmp_path / "latin.txt").write_bytes(b"psychtool \xff\xfe")
    findings = collect_old_names(tmp_path, ["text.md", "bin.dat", "latin.txt", "gone.md"])
    assert [(f.path, f.line) for f in findings] == [("text.md", 1)]


def test_cli_collect_flags_a_tracked_file_and_ignores_untracked(tmp_path: Path) -> None:
    def git(*args: str) -> None:
        subprocess.run(  # noqa: S603 - fixed git arguments
            ["git", "-C", str(tmp_path), *args],  # noqa: S607
            check=True,
            capture_output=True,
        )

    git("init")
    (tmp_path / "README.md").write_text("one\nPsychtool\n", encoding="utf-8")
    (tmp_path / "untracked.md").write_text("psychtool\n", encoding="utf-8")
    git("add", "README.md")
    assert list_tracked(tmp_path) == ["README.md"]
    flagged = [f for f in collect(tmp_path) if f.rule == RULE_OLD_NAME]
    assert [(f.path, f.line) for f in flagged] == [("README.md", 2)]


def test_list_tracked_outside_a_git_checkout_is_empty(tmp_path: Path) -> None:
    assert list_tracked(tmp_path) == []


def test_repository_has_no_old_name_outside_the_allowlist() -> None:
    assert [f.render() for f in collect_old_names(ROOT, list_tracked(ROOT))] == []
