"""Examples for the legacy-import planlint rule (old package names, rename guard)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools.planlint.cli import collect
from tools.planlint.legacy_imports import RULE_LEGACY_IMPORT, check_legacy_imports, collect_legacy_imports

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("source", "line", "key"),
    [
        ("import psychtool\n", 1, "psychtool"),
        ("import psychtool.core.extract\n", 1, "psychtool.core.extract"),
        ("import os, psychtool.core.redact as r\n", 1, "psychtool.core.redact"),
        ("x = 1\nfrom psychtool import core\n", 2, "psychtool"),
        ("from psychtool.core.extract import RuleExtractor\n", 1, "psychtool.core.extract"),
        ("def f() -> None:\n    from psychtool.core import redact\n", 2, "psychtool.core"),
        ("from psychtool.core import (\n    redact,\n    spans,\n)\n", 1, "psychtool.core"),
        ("import psychtool_next\n", 1, "psychtool_next"),
        ("from psychtool_next.domain import spans\n", 1, "psychtool_next.domain"),
        ("import psychtool_next.domain.extract as e\n", 1, "psychtool_next.domain.extract"),
    ],
)
def test_old_name_import_is_reported_with_line(source: str, line: int, key: str) -> None:
    findings = check_legacy_imports(source, "casemoor/domain/x.py")
    assert [(f.rule, f.line, f.key) for f in findings] == [(RULE_LEGACY_IMPORT, line, key)]
    assert findings[0].render().startswith(f"casemoor/domain/x.py:{line}: legacy-import")


@pytest.mark.parametrize(
    "source",
    [
        "import casemoor\n",
        "from casemoor.domain import spans\n",
        "import casemoor.domain.extract as e\n",
        "from . import psychtool\n",
        "from .psychtool import x\n",
        "from . import psychtool_next\n",
        "# import psychtool.core\n",
        's = "from psychtool import core"\n',
        "import psychtools\n",
        "import psychtool_nextgen\n",
        "def broken(:\n",
    ],
)
def test_allowed_or_unparseable_source_has_no_finding(source: str) -> None:
    assert check_legacy_imports(source, "casemoor/x.py") == []


def test_collect_scans_casemoor_and_tests_only(tmp_path: Path) -> None:
    (tmp_path / "casemoor" / "domain").mkdir(parents=True)
    (tmp_path / "casemoor" / "domain" / "bad.py").write_text(
        "from psychtool.core import redact\n", encoding="utf-8"
    )
    (tmp_path / "casemoor" / "ok.py").write_text("import casemoor\n", encoding="utf-8")
    (tmp_path / "tests" / "next").mkdir(parents=True)
    (tmp_path / "tests" / "next" / "t.py").write_text("import psychtool_next\n", encoding="utf-8")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "s.py").write_text("import psychtool\n", encoding="utf-8")
    findings = collect_legacy_imports(tmp_path)
    assert [(f.path, f.line) for f in findings] == [
        ("casemoor/domain/bad.py", 1),
        ("tests/next/t.py", 1),
    ]
    assert collect_legacy_imports(tmp_path / "missing") == []


def test_repository_has_no_old_name_import_and_cli_runs_the_rule() -> None:
    assert collect_legacy_imports(ROOT) == []
    assert [f for f in collect(ROOT) if f.rule == RULE_LEGACY_IMPORT] == []


def test_cli_collect_reports_a_violation(tmp_path: Path) -> None:
    (tmp_path / "casemoor").mkdir()
    (tmp_path / "casemoor" / "bad.py").write_text("import psychtool.core\n", encoding="utf-8")
    assert [f.rule for f in collect(tmp_path)] == [RULE_LEGACY_IMPORT]
