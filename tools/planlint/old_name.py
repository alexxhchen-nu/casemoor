"""Forbid the old product name outside an explicit allowlist (rename requirement 4.9).

The old names are ``psychtool``, ``Psychtool``, ``PSYCHTOOL``, ``psych-tools``,
``psych_tool`` and ``psychtool_next``. Matching is case-insensitive over text, so
``Psychtool`` and ``PSYCHTOOL`` are found too; ``casemoor`` never matches. Every
tracked text file is scanned except the paths in ``ALLOWLIST``. A finding prints
only ``path:line: old-name``; the matched text is never echoed.

The allowlist lives in this one module-level tuple. Each entry is reviewed on its
own: a whole-file entry (``literals is None``) lets any old name stand, a narrow
entry lets only the listed literal strings stand (matched case-sensitively and
removed from the line before the scan), so any other old name in that file is
still a finding. Add an entry only with a stated reason, and keep it as narrow as
the file allows.

The pure functions take ``(path, text)``; listing tracked files (``git ls-files``)
is done by the CLI layer.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from tools.planlint.finding import Finding

RULE_OLD_NAME = "old-name"

# psychtool, psychtools, psych-tool(s), psych_tool(s); psychtool_next is covered by
# the ``psychtool`` prefix. Case-insensitive.
_OLD_NAME = re.compile(r"psych(?:tool|[-_]tool)", re.IGNORECASE)


@dataclass(frozen=True)
class Allowed:
    """One reviewed exception. ``pattern`` is an ``fnmatch`` glob over a POSIX path
    (``*`` also crosses ``/``). ``literals`` ``None`` allows the whole file."""

    pattern: str
    reason: str
    literals: tuple[str, ...] | None = None


ALLOWLIST: tuple[Allowed, ...] = (
    # (1) Historical_Record. Append-only or archived; never rewritten.
    Allowed("docs/adr/00[0-2][0-9]-*.md", "ADR 0001-0029 are accepted history"),
    Allowed("docs/archive/*", "archived documents"),
    Allowed("WORKLOG.md", "append-only history; entries are never rewritten"),
    Allowed("docs/adr/0030-rename-to-casemoor.md", "the rename ADR names the old name"),
    Allowed(
        "docs/handoff-casemoor-rename.md",
        "cross-repo handoff: lists the old names other repositories must search for",
    ),
    # (2) Oracle and legacy fixture data: recorded outputs of the old code.
    Allowed("tests/fixtures/oracle/*", "recorded oracle data from the removed implementation"),
    Allowed("tests/fixtures/legacy_store/*", "legacy store fixtures and their README"),
    # (3) Guards that must name the old package to forbid it.
    Allowed(".importlinter", "import contract forbids the old package names"),
    Allowed("tools/planlint/legacy_imports.py", "legacy-import rule lists the old names"),
    Allowed("tests/planlint/test_legacy_imports.py", "examples for the legacy-import rule"),
    Allowed("tests/next/test_import_contracts.py", "tests the no-old-names contract"),
    Allowed("tools/planlint/old_name.py", "this rule defines the old names"),
    Allowed("tests/planlint/test_old_name.py", "examples for this rule"),
    # (4) Database migration: only the previous file name may appear.
    Allowed(
        "casemoor/adapters/store/location.py",
        "previous database file name",
        ("psychtool_next.db",),
    ),
    Allowed(
        "casemoor/interfaces/cli/db_cmd.py",
        "previous database file name",
        ("psychtool_next.db",),
    ),
    Allowed(
        "tests/next/test_db_location.py",
        "previous database file names (psychtool_next.db, and psychtool.db the "
        "pre-rebuild file used as a non-default name)",
        ("psychtool_next.db", "psychtool.db"),
    ),
    Allowed(
        "tests/next/test_db_migrate.py",
        "previous database file name",
        ("psychtool_next.db",),
    ),
    # (5) Old environment prefix: warned about, never read.
    Allowed(
        "casemoor/config_env.py",
        "old environment prefix that triggers the warning",
        ("PSYCHTOOL_",),
    ),
    Allowed(
        "tests/next/test_config_env.py",
        "old environment prefix, plus the near-miss name PSYCHTOOLX the test "
        "proves is not treated as the prefix",
        ("PSYCHTOOL_", "PSYCHTOOLX"),
    ),
    # (6) Spec identifiers, historical baseline keys, and the pre-rename remote.
    Allowed(".kiro/specs/*", "spec directories keep their ids and historical text"),
    Allowed("tools/planlint/baseline.txt", "keys of historical WORKLOG lines"),
    Allowed(
        "HANDOFF.md",
        "former remote slug (historical statement) and the psychtool-redesign spec id",
        ("alexxhchen-nu/psychtool", "psychtool-redesign"),
    ),
)


def _allowance(path: str) -> Allowed | None:
    for entry in ALLOWLIST:
        if fnmatchcase(path, entry.pattern):
            return entry
    return None


def check_old_name(path: str, text: str) -> list[Finding]:
    """Report each line of ``text`` that holds an old name not covered by the allowlist."""
    allowed = _allowance(path)
    if allowed is not None and allowed.literals is None:
        return []
    literals = allowed.literals if allowed is not None and allowed.literals else ()
    findings: list[Finding] = []
    for number, line in enumerate(text.splitlines(), start=1):
        for literal in sorted(literals, key=len, reverse=True):
            line = line.replace(literal, "")
        match = _OLD_NAME.search(line)
        if match is not None:
            findings.append(
                Finding(path=path, line=number, rule=RULE_OLD_NAME, message="", key=match.group(0))
            )
    return findings


def check_old_names(files: Mapping[str, str]) -> list[Finding]:
    """Run ``check_old_name`` over ``{path: text}``, ordered by path then line."""
    findings: list[Finding] = []
    for path in sorted(files):
        findings += check_old_name(path, files[path])
    return findings


def collect_old_names(root: Path, tracked: Iterable[str]) -> list[Finding]:
    """Scan the tracked files under ``root``. Missing, binary and non-UTF-8 files are skipped."""
    files: dict[str, str] = {}
    for rel in tracked:
        target = root / rel
        if not target.is_file():
            continue
        data = target.read_bytes()
        if b"\0" in data:
            continue
        try:
            files[rel] = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
    return check_old_names(files)
