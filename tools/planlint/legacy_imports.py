"""Forbid imports of the old package names from ``casemoor`` and ``tests`` (rename guard).

The product was renamed from the old package names ``psychtool`` (removed legacy
implementation) and ``psychtool_next`` (the rebuilt package before the rename) to
``casemoor``. Nothing under ``casemoor/`` or ``tests/`` may import either old name.
Only the exact top-level names are reported (``psychtools`` is not); relative
imports are never old names. The scan uses ``ast``, so comments and strings are
never matched. The import-linter contract ``no-old-names`` guards ``casemoor/`` too;
this rule also covers ``tests/``, which import-linter does not analyse.
"""

from __future__ import annotations

import ast
from pathlib import Path

from tools.planlint.finding import Finding

RULE_LEGACY_IMPORT = "legacy-import"
OLD_PACKAGES = ("psychtool", "psychtool_next")
SCAN_ROOTS = ("casemoor", "tests")


def _is_old_name(module: str | None) -> bool:
    return module is not None and any(
        module == name or module.startswith(name + ".") for name in OLD_PACKAGES
    )


def check_legacy_imports(source: str, path: str) -> list[Finding]:
    """Report each ``import <old>[.x]`` and ``from <old>[.x] import y`` in ``source``.

    A file that does not parse yields no findings here; ruff and mypy report
    syntax errors.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names if _is_old_name(alias.name)]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and _is_old_name(node.module):
            names = [node.module or OLD_PACKAGES[0]]
        else:
            continue
        findings += [
            Finding(
                path=path,
                line=node.lineno,
                rule=RULE_LEGACY_IMPORT,
                message=f"imports an old package name ({name}); import casemoor instead",
                key=name,
            )
            for name in names
        ]
    return sorted(findings, key=lambda f: (f.line, f.key))


def collect_legacy_imports(root: Path) -> list[Finding]:
    """Scan every ``casemoor/**/*.py`` and ``tests/**/*.py`` under ``root``."""
    findings: list[Finding] = []
    for scan_root in SCAN_ROOTS:
        base = root / scan_root
        if not base.is_dir():
            continue
        for file in sorted(base.rglob("*.py")):
            rel = file.relative_to(root).as_posix()
            findings += check_legacy_imports(file.read_text(encoding="utf-8"), rel)
    return findings
