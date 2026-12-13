"""Learning_Note and capability review-entry checks (requirements 9.1, 9.3-9.5).

Every note under ``docs/solutions/`` (except ``README.md``) needs YAML front
matter with ``lesson`` and ``guard``. ``guard`` is a repo-relative path to the
test or lint rule that enforces the lesson, optionally ``path::test_name``.
Every capability named for cut-over (``planlint --cutover NAME``) needs a WORKLOG
review entry. No configuration file is read.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping

from tools.planlint.finding import Finding
from tools.planlint.worklog import split_entries

RULE_FRONT_MATTER = "solution-front-matter"
RULE_GUARD = "solution-guard"
RULE_REVIEW_ENTRY = "capability-review-entry"

REQUIRED_FIELDS = ("lesson", "guard")

_KEY_VALUE = re.compile(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$")
_REVIEW_MARKER = re.compile(r"Review\s*:|評審|评审", re.IGNORECASE)


def parse_front_matter(text: str) -> dict[str, str] | None:
    """Return top-level ``key: value`` pairs of a leading ``---`` block, or None."""
    lines = text.lstrip("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    fields: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return fields
        match = _KEY_VALUE.match(line)
        if match:
            fields[match.group(1)] = match.group(2).strip().strip("\"'")
    return None


def split_guard(guard: str) -> tuple[str, str | None]:
    """Split ``path::name`` into ``(path, name)``; ``name`` is None when absent."""
    path, sep, name = guard.partition("::")
    return path.strip(), (name.strip() or None) if sep else None


def check_solution_note(
    text: str, path: str, read_guard: Callable[[str], str | None]
) -> list[Finding]:
    """Check one note. ``read_guard(rel)`` returns file text, or None if absent."""
    fields = parse_front_matter(text)
    if fields is None:
        return [Finding(path, 1, RULE_FRONT_MATTER, "missing YAML front matter", path)]
    findings: list[Finding] = []
    for name in REQUIRED_FIELDS:
        if not fields.get(name):
            findings.append(
                Finding(
                    path, 1, RULE_FRONT_MATTER, f"front matter lacks `{name}`", f"{path}:{name}"
                )
            )
    guard = fields.get("guard")
    if not guard:
        return findings
    guard_path, test_name = split_guard(guard)
    guard_text = read_guard(guard_path) if guard_path else None
    if guard_text is None:
        findings.append(
            Finding(path, 1, RULE_GUARD, f"guard file does not exist: {guard_path}", guard)
        )
    elif (
        test_name is not None
        and re.search(rf"\bdef\s+{re.escape(test_name)}\b", guard_text) is None
    ):
        findings.append(
            Finding(path, 1, RULE_GUARD, f"guard `{test_name}` not found in {guard_path}", guard)
        )
    return findings


def check_review_entries(
    capabilities: Mapping[str, str], worklog_text: str, path: str = "WORKLOG.md"
) -> list[Finding]:
    """Every capability mapped to ``new`` needs a WORKLOG entry with a review marker."""
    entries = [
        "\n".join([e.heading, *(line for _, line in e.body)]) for e in split_entries(worklog_text)
    ]
    findings: list[Finding] = []
    for name, setting in capabilities.items():
        if setting != "new":
            continue
        if not any(_REVIEW_MARKER.search(e) and name in e for e in entries):
            findings.append(
                Finding(
                    path,
                    1,
                    RULE_REVIEW_ENTRY,
                    f"capability `{name}` is `new` but has no WORKLOG review entry",
                    name,
                )
            )
    return findings
