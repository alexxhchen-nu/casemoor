"""Differential tests: domain protected-content screen vs recorded legacy output (task 6.11).

Requirements 10.2, 10.5, 4.1; switched to Oracle_Fixtures in casemoor-rename task 3.1
(Requirements 3.1, 3.2). The legacy outputs are in ``tests/fixtures/oracle/protected-*.json``
and nothing here imports the legacy package. Fail-closed behavior (R13-AC2) and the NFKC
normalization step are pinned by their own tests so a weakened implementation
turns them red. One intended difference from legacy, kept explicit as ALLOWLIST below:
format characters (Cf) cannot hide a term (tests below); that corpus is kept out of the
legacy-differential lists.
"""

from __future__ import annotations

import pytest
from psychtool_next.domain import protected as new
from psychtool_next.domain.material import Passage as NewPassage
from tests.next import oracle_fixtures as oracle
from tests.next.domain_corpus import PROTECTED_TEXTS

# Intended difference (R13): legacy lets a zero-width split through, the rebuild blocks it.
# The recorded legacy answer for each text here is "not protected"; the rebuild must say
# "protected". Every other recorded case must match exactly.
ALLOWLIST = {"n\u200borm table"}

_IS_PROTECTED_CASES = oracle.load("protected-is_protected")
_IS_PROTECTED = {c.input: c.output for c in _IS_PROTECTED_CASES}

# Number of comparisons the differential tests made against legacy before the legacy
# package was retired (task 3.1). The recorded fixtures must never hold fewer.
RECORDED_CASE_FLOOR = {
    "protected-is_protected": 195,
    "protected-find_protected": 2,
    "protected-filter_protected_passages": 6,
    "protected-vocabulary": 6,
    "protected-zero_width_allowlist": 1,
}


def test_recorded_case_counts_do_not_shrink() -> None:
    for name, floor in RECORDED_CASE_FLOOR.items():
        assert len(oracle.load(name)) >= floor, name


@pytest.mark.parametrize("text", [c.input for c in _IS_PROTECTED_CASES])
def test_is_protected_matches_legacy(text: str) -> None:
    assert oracle.encode(new.is_protected(text)) == _IS_PROTECTED[text]


def test_find_protected_matches_legacy_on_whole_corpus() -> None:
    cases = oracle.load("protected-find_protected")
    assert cases[1].input == []
    assert len(cases[0].input) >= len(PROTECTED_TEXTS)
    for case in cases:
        assert oracle.encode(new.find_protected(case.input)) == case.output
    assert cases[1].output == []


def test_corpus_exercises_both_outcomes() -> None:
    flags = {new.is_protected(t) for t in PROTECTED_TEXTS}
    assert flags == {True, False}


@pytest.mark.parametrize(
    "text",
    [
        "Ｎｏｒｍ　ｔａｂｌｅ",
        "ｎｏｒｍｓ",
        "ＴＥＳＴ　ＩＴＥＭＳ",
        "test\u3000question",
        "TEST\u00a0ITEM",
    ],
)
def test_nfkc_variants_are_blocked(text: str) -> None:
    assert new.is_protected(text) is True


@pytest.mark.parametrize("text", ["normal", "normally", "abnormal", "enormous", "plain sentence"])
def test_word_boundaries_do_not_over_block(text: str) -> None:
    assert new.is_protected(text) is False


@pytest.mark.parametrize(
    "text",
    [
        "n\u200borm table",  # zero-width space inside a term
        "the\u200bnorm table",  # zero-width space used as a word separator
        "no\u00adrm tables",  # soft hyphen inside a term
        "te\u2060st\u200d item",  # word joiner and zero-width joiner
        "\ufeffscoring\u200b rules",  # BOM and zero-width space around a space
        "原\u200b题",  # Chinese term split by a zero-width space
    ],
)
def test_format_characters_cannot_hide_a_protected_term(text: str) -> None:
    """Deliberate difference from legacy (R13): Cf characters are not a bypass."""
    assert new.is_protected(text) is True


def test_legacy_lets_a_zero_width_split_through_and_the_rebuild_does_not() -> None:
    (case,) = oracle.load("protected-zero_width_allowlist")
    assert {case.input} == ALLOWLIST
    assert case.output is False  # recorded legacy answer
    assert new.is_protected(case.input) is True


@pytest.mark.parametrize(
    "text", ["no\u00adrmal text", "ab\u200bnormal", "enor\u200bmous", "zero\u200bwidth"]
)
def test_format_characters_do_not_make_ordinary_words_protected(text: str) -> None:
    assert new.is_protected(text) is False


def test_filter_blocks_a_zero_width_split_and_reports_a_hash() -> None:
    kept, count, digest = new.filter_protected_passages(
        [NewPassage("a", "fine"), NewPassage("b", "n\u200borm table")]
    )
    assert [p.text for p in kept] == ["fine"]
    assert count == 1
    assert digest is not None


def _passages(texts: list[str]) -> list[NewPassage]:
    return [NewPassage(f"q{i}", t) for i, t in enumerate(texts, start=1)]


@pytest.mark.parametrize(
    "texts",
    [
        [],
        ["fine one", "fine two"],
        ["the norm table", "fine two"],
        ["fine one", "原题", "fine three", "scoring rules", "fine five"],
        ["常模", "评分标准"],
        ["Ｎｏｒｍ　ｔａｂｌｅ", "ok"],
    ],
)
def test_filter_protected_passages_matches_legacy(texts: list[str]) -> None:
    expected = {tuple(c.input): c.output for c in oracle.load("protected-filter_protected_passages")}
    new_kept, new_count, new_hash = new.filter_protected_passages(_passages(texts))
    got = ([(p.id, p.text) for p in new_kept], new_count, new_hash)
    assert oracle.encode(got) == expected[tuple(texts)]


def test_filter_renumbers_kept_passages_contiguously() -> None:
    kept, count, digest = new.filter_protected_passages(
        _passages(["a ok", "the norm table", "b ok", "原题", "c ok"])
    )
    assert [p.id for p in kept] == ["p001", "p002", "p003"]
    assert count == 2
    assert digest is not None


def test_screen_failure_is_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_texts: object) -> list[int]:
        raise RuntimeError("secret passage text must not leak")

    monkeypatch.setattr(new, "find_protected", boom)
    with pytest.raises(new.ProtectedContentError) as raised:
        new.filter_protected_passages(_passages(["anything"]))
    assert raised.value.reason == new.PROTECTED_CHECK_FAILED_REASON
    assert "secret" not in str(raised.value)
    assert raised.value.__cause__ is None
    assert raised.value.__suppress_context__ is True


def test_matcher_error_inside_is_protected_reaches_the_fail_closed_wrapper(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Broken:
        def search(self, _text: str) -> object:
            raise RuntimeError("regex engine failed")

    monkeypatch.setattr(new, "_PROTECTED_RE", Broken())
    with pytest.raises(new.ProtectedContentError) as raised:
        new.filter_protected_passages(_passages(["anything"]))
    assert raised.value.reason == new.PROTECTED_CHECK_FAILED_REASON


def test_rejection_vocabulary_matches_legacy() -> None:
    for case in oracle.load("protected-vocabulary"):
        kind, name = case.input
        if kind == "constant":
            got = getattr(new, name)
        else:
            got = str(new.ProtectedContentError(getattr(new, name)))
        assert oracle.encode(got) == case.output, case.input
    with pytest.raises(ValueError, match="unknown protected-content reason"):
        new.ProtectedContentError("other")
