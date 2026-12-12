from __future__ import annotations

from tools.planlint.solutions import (
    RULE_FRONT_MATTER,
    RULE_GUARD,
    RULE_REVIEW_ENTRY,
    check_review_entries,
    check_solution_note,
    parse_front_matter,
    split_guard,
)

NOTE = "---\nmodule: m\ntags: [a]\nproblem_type: bug\nlesson: L\nguard: {guard}\n---\nbody\n"
FILES = {"tests/t.py": "def test_x():\n    pass\n"}


def read(rel: str) -> str | None:
    return FILES.get(rel)


def rules(text: str) -> list[str]:
    return [f.rule for f in check_solution_note(text, "docs/solutions/n.md", read)]


def test_parse_front_matter() -> None:
    assert parse_front_matter("---\na: 1\nb: 'x'\n---\n") == {"a": "1", "b": "x"}
    assert parse_front_matter("no front matter") is None
    assert parse_front_matter("---\na: 1\n") is None


def test_split_guard() -> None:
    assert split_guard("tests/t.py::test_x") == ("tests/t.py", "test_x")
    assert split_guard("tests/t.py") == ("tests/t.py", None)


def test_valid_note_passes() -> None:
    assert rules(NOTE.format(guard="tests/t.py::test_x")) == []
    assert rules(NOTE.format(guard="tests/t.py")) == []


def test_missing_front_matter() -> None:
    assert rules("# just text") == [RULE_FRONT_MATTER]


def test_missing_lesson_and_guard() -> None:
    assert rules("---\nmodule: m\n---\n") == [RULE_FRONT_MATTER, RULE_FRONT_MATTER]


def test_missing_guard_file() -> None:
    assert rules(NOTE.format(guard="tests/none.py")) == [RULE_GUARD]


def test_missing_guard_test_name() -> None:
    assert rules(NOTE.format(guard="tests/t.py::test_y")) == [RULE_GUARD]


WORKLOG = """## 2026-01-01 10:00 UTC
### 變更
- Review: upload 已評審
## 2026-01-02 10:00 UTC
### 變更
- egress 完成
"""


def test_new_capability_with_review_entry_passes() -> None:
    assert check_review_entries({"upload": "new"}, WORKLOG) == []


def test_new_capability_without_review_entry_is_a_finding() -> None:
    found = check_review_entries({"egress": "new", "upload": "legacy"}, WORKLOG)
    assert [(f.rule, f.key) for f in found] == [(RULE_REVIEW_ENTRY, "egress")]


def test_legacy_or_empty_config_has_no_findings() -> None:
    assert check_review_entries({"egress": "legacy"}, WORKLOG) == []
    assert check_review_entries({}, WORKLOG) == []
