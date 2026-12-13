"""Forbid imports of the legacy ``psychtool`` package from ``psychtool_next`` (task 6.13).

Requirements 10.1 and 3.4. The rebuilt package must not depend on the legacy one.
``psychtool_next`` itself is allowed; only the exact top-level name ``psychtool`` is
reported. The scan uses ``ast``, so comments and strings are never matched.
"""

from __future__ import annotations

import ast
from pathlib import Path

from tools.planlint.finding import Finding

RULE_LEGACY_IMPORT = "legacy-import"
LEGACY_PACKAGE = "psychtool"
SCAN_ROOT = "psychtool_next"


def _is_legacy(module: str | None) -> bool:
    return module is not None and (
        module == LEGACY_PACKAGE or module.startswith(LEGACY_PACKAGE + ".")
    )


def check_legacy_imports(source: str, path: str) -> list[Finding]:
    """Report each ``import psychtool[.x]`` and ``from psychtool[.x] import y`` in ``source``.

    Relative imports are never legacy. A file that does not parse yields no
    findings here; ruff and mypy report syntax errors.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names if _is_legacy(alias.name)]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and _is_legacy(node.module):
            names = [node.module or LEGACY_PACKAGE]
        else:
            continue
        findings += [
            Finding(
                path=path,
                line=node.lineno,
                rule=RULE_LEGACY_IMPORT,
                message=f"imports the legacy package ({name}); psychtool_next must not",
                key=name,
            )
            for name in names
        ]
    return sorted(findings, key=lambda f: (f.line, f.key))


def collect_legacy_imports(root: Path) -> list[Finding]:
    """Scan every ``psychtool_next/**/*.py`` under ``root``."""
    base = root / SCAN_ROOT
    if not base.is_dir():
        return []
    findings: list[Finding] = []
    for file in sorted(base.rglob("*.py")):
        rel = file.relative_to(root).as_posix()
        findings += check_legacy_imports(file.read_text(encoding="utf-8"), rel)
    return findings
