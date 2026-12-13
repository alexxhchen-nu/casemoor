"""The Python and TypeScript wording guards must not drift apart.

Task 6.12, Requirements 10.3, 10.5; CODING_STANDARDS.md ("拦截与守卫"). Reads
``web/src/citecheck.ts`` as text (never executes it, never edits it) and compares
every phrase list, regex and fixed reason with ``psychtool_next.domain.citecheck``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from psychtool_next.domain import citecheck as new

TS_PATH = Path(__file__).resolve().parents[2] / "web" / "src" / "citecheck.ts"


@pytest.fixture(scope="module")
def ts_source() -> str:
    return TS_PATH.read_text(encoding="utf-8")


def _ts_string_array(source: str, name: str) -> tuple[str, ...]:
    match = re.search(rf"export const {name} = \[(.*?)\] as const", source, re.DOTALL)
    assert match is not None, f"{name} not found in citecheck.ts"
    return tuple(re.findall(r"'([^']*)'", match.group(1)))


def _ts_string_const(source: str, name: str) -> str:
    match = re.search(rf"export const {name} =\s*'([^']*)'", source)
    assert match is not None, f"{name} not found in citecheck.ts"
    return match.group(1)


def _ts_regex_literal(source: str, name: str) -> tuple[str, str]:
    match = re.search(rf"const {name} = /(.+)/([a-z]*)\s*$", source, re.MULTILINE)
    assert match is not None, f"{name} not found in citecheck.ts"
    return match.group(1), match.group(2)


def _ts_regex_array(source: str, name: str) -> list[tuple[str, str]]:
    match = re.search(rf"const {name}: RegExp\[\] = \[(.*?)\n\]", source, re.DOTALL)
    assert match is not None, f"{name} not found in citecheck.ts"
    return re.findall(r"^\s*/(.+)/([a-z]*),\s*$", match.group(1), re.MULTILINE)


def test_phrase_lists_equal(ts_source: str) -> None:
    assert _ts_string_array(ts_source, "RECOMMENDATION_STEMS") == new.RECOMMENDATION_STEMS
    assert (
        _ts_string_array(ts_source, "RECOMMENDATION_SHOULD_PATTERNS")
        == new.RECOMMENDATION_SHOULD_PATTERNS
    )
    assert _ts_string_array(ts_source, "RECOMMENDATION_PHRASES") == new.RECOMMENDATION_PHRASES
    assert _ts_string_array(ts_source, "DRAFT_DIAGNOSIS_PHRASES") == new.DRAFT_DIAGNOSIS_PHRASES


def test_lists_are_not_empty_and_keep_the_narrowed_stems(ts_source: str) -> None:
    stems = _ts_string_array(ts_source, "RECOMMENDATION_STEMS")
    assert stems
    assert "refer" not in stems
    assert "treatment plan" in _ts_string_array(ts_source, "RECOMMENDATION_PHRASES")


def test_referral_regex_equal(ts_source: str) -> None:
    pattern, flags = _ts_regex_literal(ts_source, "RECOMMENDATION_REFERRAL_RE")
    assert pattern == new.REFERRAL_PATTERN
    assert flags == "i"


def test_should_regex_equal(ts_source: str) -> None:
    pattern, flags = _ts_regex_literal(ts_source, "RECOMMENDATION_SHOULD_RE")
    words = "|".join(p.split(" ", 1)[1] for p in new.RECOMMENDATION_SHOULD_PATTERNS)
    assert pattern == rf"\bshould\s+(?:{words})\b"
    assert flags == "i"
    assert new._SHOULD_RE.pattern == pattern


def test_stem_regex_is_built_from_the_stem_list(ts_source: str) -> None:
    assert "RECOMMENDATION_STEMS.join('|')" in ts_source
    assert new._STEM_RE.pattern == r"\b(?:" + "|".join(new.RECOMMENDATION_STEMS) + r")\w*"


def test_criterion_patterns_equal(ts_source: str) -> None:
    ts_patterns = _ts_regex_array(ts_source, "CRITERION_PATTERNS")
    py_patterns = [
        (p.pattern, "i" if p.flags & re.IGNORECASE else "") for p in new.CRITERION_PATTERNS
    ]
    assert len(ts_patterns) == 6
    assert ts_patterns == py_patterns


def test_fixed_reasons_equal(ts_source: str) -> None:
    assert _ts_string_const(ts_source, "SUMMARY_DRAFT_REASON") == new.SUMMARY_DRAFT_REASON
    assert _ts_string_const(ts_source, "DRAFT_FILTER_REASON") == new.DRAFT_FILTER_REASON
