"""import-linter 契約守門測試（任務 3.5，需求 3.4、3.5）。"""

from __future__ import annotations

import shutil
import subprocess  # noqa: S404
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LINT = Path(sys.executable).with_name("lint-imports.exe" if sys.platform == "win32" else "lint-imports")


def _run(cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [str(LINT), "--config", ".importlinter"],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def _temp_copy(tmp_path: Path) -> Path:
    shutil.copytree(
        ROOT / "psychtool_next",
        tmp_path / "psychtool_next",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    shutil.copy(ROOT / ".importlinter", tmp_path / ".importlinter")
    return tmp_path


def test_real_repo_passes() -> None:
    result = _run(ROOT)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("layer_file", "offending", "expected"),
    [
        ("domain/bad.py", "from psychtool_next import application\n", "psychtool_next.application"),
        ("application/bad.py", "from psychtool_next import adapters\n", "psychtool_next.adapters"),
        ("adapters/bad.py", "from psychtool_next import interfaces\n", "psychtool_next.interfaces"),
    ],
)
def test_inward_layer_violation_is_reported(
    tmp_path: Path, layer_file: str, offending: str, expected: str
) -> None:
    root = _temp_copy(tmp_path)
    (root / "psychtool_next" / layer_file).write_text(offending, encoding="utf-8")
    result = _run(root)
    assert result.returncode != 0
    assert "BROKEN" in result.stdout
    assert expected in result.stdout


@pytest.mark.parametrize("module", ["fastapi", "sqlite3", "typer", "textual"])
def test_domain_forbidden_external_import_is_reported(tmp_path: Path, module: str) -> None:
    root = _temp_copy(tmp_path)
    (root / "psychtool_next" / "domain" / "bad.py").write_text(
        f"import {module}\n", encoding="utf-8"
    )
    result = _run(root)
    assert result.returncode != 0
    assert "domain-pure" in result.stdout or "不得依賴" in result.stdout
    assert module in result.stdout

@pytest.mark.parametrize(
    "offending",
    [
        "import psychtool.core.extract\n",
        "from psychtool.core import extract\n",
        "import psychtool\n",
    ],
)
@pytest.mark.parametrize(
    "layer_file", ["domain/bad.py", "application/bad.py", "adapters/bad.py", "interfaces/bad.py"]
)
def test_legacy_package_import_is_reported_in_every_layer(
    tmp_path: Path, layer_file: str, offending: str
) -> None:
    root = _temp_copy(tmp_path)
    (root / "psychtool_next" / layer_file).write_text(offending, encoding="utf-8")
    result = _run(root)
    assert result.returncode != 0
    assert "BROKEN" in result.stdout
    assert "不得匯入舊版 psychtool 套件 BROKEN" in result.stdout
    assert f"psychtool_next.{layer_file.removesuffix('.py').replace('/', '.')} -> psychtool" in (
        result.stdout
    )


def test_no_legacy_contract_does_not_flag_the_package_itself(tmp_path: Path) -> None:
    root = _temp_copy(tmp_path)
    (root / "psychtool_next" / "adapters" / "fine.py").write_text(
        "import psychtool_next.domain.spans\n", encoding="utf-8"
    )
    result = _run(root)
    assert "不得匯入舊版 psychtool 套件 BROKEN" not in result.stdout
    assert result.returncode == 0, result.stdout + result.stderr
