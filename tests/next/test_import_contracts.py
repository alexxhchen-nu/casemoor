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
        ROOT / "casemoor",
        tmp_path / "casemoor",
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
        ("domain/bad.py", "from casemoor import application\n", "casemoor.application"),
        ("application/bad.py", "from casemoor import adapters\n", "casemoor.adapters"),
        ("adapters/bad.py", "from casemoor import interfaces\n", "casemoor.interfaces"),
    ],
)
def test_inward_layer_violation_is_reported(
    tmp_path: Path, layer_file: str, offending: str, expected: str
) -> None:
    root = _temp_copy(tmp_path)
    (root / "casemoor" / layer_file).write_text(offending, encoding="utf-8")
    result = _run(root)
    assert result.returncode != 0
    assert "BROKEN" in result.stdout
    assert expected in result.stdout


@pytest.mark.parametrize("module", ["fastapi", "sqlite3", "typer", "textual"])
def test_domain_forbidden_external_import_is_reported(tmp_path: Path, module: str) -> None:
    root = _temp_copy(tmp_path)
    (root / "casemoor" / "domain" / "bad.py").write_text(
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
        "import psychtool_next\n",
        "from psychtool_next.domain import spans\n",
    ],
)
@pytest.mark.parametrize(
    "layer_file", ["domain/bad.py", "application/bad.py", "adapters/bad.py", "interfaces/bad.py"]
)
def test_old_name_package_import_is_reported_in_every_layer(
    tmp_path: Path, layer_file: str, offending: str
) -> None:
    root = _temp_copy(tmp_path)
    (root / "casemoor" / layer_file).write_text(offending, encoding="utf-8")
    result = _run(root)
    assert result.returncode != 0
    assert "BROKEN" in result.stdout
    assert "不得匯入舊名套件 psychtool 與 psychtool_next BROKEN" in result.stdout
    module = f"casemoor.{layer_file.removesuffix('.py').replace('/', '.')}"
    assert f"{module} -> psychtool" in result.stdout


def test_no_old_names_contract_does_not_flag_the_package_itself(tmp_path: Path) -> None:
    root = _temp_copy(tmp_path)
    (root / "casemoor" / "adapters" / "fine.py").write_text(
        "import casemoor.domain.spans\n", encoding="utf-8"
    )
    result = _run(root)
    assert "不得匯入舊名套件 psychtool 與 psychtool_next BROKEN" not in result.stdout
    assert result.returncode == 0, result.stdout + result.stderr
