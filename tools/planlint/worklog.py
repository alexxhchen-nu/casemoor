"""WORKLOG entry field check (requirement 2.4).

An entry starts at a ``## `` heading outside code fences and runs to the next
one. ``---`` separator lines are not part of an entry body.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from tools.planlint.finding import Finding

RULE_TIMESTAMP = "worklog-timestamp"
RULE_MODEL = "worklog-model"
RULE_CHANGE = "worklog-change"
RULE_VERIFICATION = "worklog-verification"
RULE_OPEN_ITEMS = "worklog-open-items"

# Date, HH:MM, then a timezone: abbreviation, UTC offset, or IANA name.
_TIMESTAMP = re.compile(
    r"^##\s+\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?\s*"
    r"(?:[A-Z]{2,5}\b|Z\b|[+-]\d{2}:?\d{2}\b|[A-Za-z]+/[A-Za-z_]+)"
)
_MODEL = re.compile(r"^\*\*[执執]行模型\*\*\s*[:\uff1a]\s*\S")
_HEADING = re.compile(r"^(#{2,3})\s+(.*)$")

_CHANGE_PREFIXES = ("變更", "变更", "Change", "Changes")
_VERIFICATION_PREFIXES = ("實際核驗", "实际核验", "驗證", "验证", "Verification")
_OPEN_PREFIXES = ("未解決", "未解决", "Unresolved", "Open items", "Open Items")


@dataclass(frozen=True)
class Entry:
    heading: str
    line: int
    body: tuple[tuple[int, str], ...]


def split_entries(text: str) -> list[Entry]:
    """Split WORKLOG text into entries at ``## `` headings outside fences."""
    entries: list[Entry] = []
    heading: str | None = None
    start = 0
    body: list[tuple[int, str]] = []
    in_fence = False
    for number, line in enumerate(text.splitlines(), start=1):
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
        if not in_fence and line.startswith("## "):
            if heading is not None:
                entries.append(Entry(heading, start, tuple(body)))
            heading, start, body = line, number, []
            continue
        if heading is not None:
            body.append((number, line))
    if heading is not None:
        entries.append(Entry(heading, start, tuple(body)))
    return entries


def _section_titles(entry: Entry) -> list[str]:
    titles: list[str] = []
    in_fence = False
    for _, line in entry.body:
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
        if in_fence:
            continue
        match = _HEADING.match(line)
        if match and len(match.group(1)) == 3:
            titles.append(match.group(2).strip())
    return titles


def _has_section(titles: list[str], prefixes: tuple[str, ...]) -> bool:
    return any(title.startswith(prefixes) for title in titles)


def check_worklog(text: str, path: str = "WORKLOG.md") -> list[Finding]:
    """Report entries missing a timestamp with timezone, model, or required sections."""
    findings: list[Finding] = []
    for entry in split_entries(text):
        key = entry.heading
        if _TIMESTAMP.match(entry.heading) is None:
            findings.append(
                Finding(
                    path,
                    entry.line,
                    RULE_TIMESTAMP,
                    "heading needs a date, time and timezone",
                    key,
                )
            )
        if not any(_MODEL.match(line) for _, line in entry.body):
            findings.append(
                Finding(path, entry.line, RULE_MODEL, "missing **執行模型** line with a value", key)
            )
        titles = _section_titles(entry)
        for rule, prefixes, label in (
            (RULE_CHANGE, _CHANGE_PREFIXES, "change"),
            (RULE_VERIFICATION, _VERIFICATION_PREFIXES, "verification"),
            (RULE_OPEN_ITEMS, _OPEN_PREFIXES, "open-items"),
        ):
            if not _has_section(titles, prefixes):
                findings.append(Finding(path, entry.line, rule, f"missing {label} section", key))
    return findings
