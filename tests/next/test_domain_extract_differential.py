"""Differential tests: domain extraction, spans, evidence ids and categories vs legacy.

Task 6.11 (Requirements 10.2, 10.5), switched to Oracle_Fixtures in casemoor-rename
task 3.1 (Requirements 3.1, 3.2). The legacy outputs are recorded in
``tests/fixtures/oracle/{extract,categorize}-*.json``; nothing here imports the legacy
package. No intended differences exist here, so there is no allowlist; any mismatch
is a bug in the new code.
"""

from __future__ import annotations

import time

import pytest
from psychtool_next.domain import categorize as new_cat
from psychtool_next.domain import extract as new_ext
from psychtool_next.domain.evidence import evidence_id as new_evidence_id
from psychtool_next.domain.material import Material as NewMaterial
from psychtool_next.domain.material import Passage as NewPassage
from psychtool_next.domain.spans import Span as NewSpan
from psychtool_next.domain.spans import span_text as new_span_text
from psychtool_next.domain.spans import verify_quote as new_verify_quote
from tests.next import oracle_fixtures as oracle
from tests.next.domain_corpus import (
    TRICKY_QUOTES,
    MaterialRow,
    fixture_materials,
    fixture_texts,
)

_EXTRACT_EVIDENCE = oracle.load("extract-extract_evidence")
_EXTRACT_CANDIDATES = oracle.load("extract-extract_candidates")
_SUGGEST_CASES = oracle.load("categorize-suggest_category_and_role")
_SUGGEST = {c.input: c.output for c in _SUGGEST_CASES}

# Number of comparisons the differential tests made against legacy before the legacy
# package was retired (task 3.1). The recorded fixtures must never hold fewer.
RECORDED_CASE_FLOOR = {
    "extract-extract_evidence": 36,
    "extract-extract_candidates": 36,
    "extract-extract_candidates_blank_provider": 1,
    "extract-evidence_id": 4,
    "categorize-suggest_category_and_role": 183,
    "categorize-tables": 6,
    "extract-verify_quote_and_span_text": 13,
    "extract-span_validation": 7,
    "extract-material_provider_rule": 1,
}


def _new_material(row: MaterialRow) -> NewMaterial:
    case_id, material_id, version, provider, passages = row
    return NewMaterial(
        id=material_id,
        case_id=case_id,
        version=version,
        title=material_id,
        provider=provider,
        date="",
        passages=tuple(NewPassage(pid, text) for pid, text in passages),
    )


def _rows_id(row: MaterialRow) -> str:
    return f"{row[0]}/{row[1]}"


def test_corpus_is_not_trivially_small() -> None:
    assert len(fixture_materials()) >= 7
    assert len(fixture_texts()) >= 20


def test_recorded_case_counts_do_not_shrink() -> None:
    for name, floor in RECORDED_CASE_FLOOR.items():
        assert len(oracle.load(name)) >= floor, name


@pytest.mark.parametrize(
    ("row", "expected"),
    [pytest.param(c.input, c.output, id=_rows_id(c.input)) for c in _EXTRACT_EVIDENCE],
)
def test_extract_evidence_matches_legacy(row: MaterialRow, expected: object) -> None:
    new = new_ext.extract_evidence(new_ext.RuleExtractor(), [_new_material(row)])
    flatten_new = [
        (
            i.id,
            i.quote,
            i.paragraph,
            (i.span.material_id, i.span.material_version, i.span.passage_id),
            (i.span.start, i.span.end),
        )
        for i in new.items
    ]
    assert oracle.encode({"items": flatten_new, "dropped": new.dropped}) == expected
    # Every kept quote is the verbatim slice of its passage (no repair).
    texts = {p[0]: p[1] for p in row[4]}
    for item in new.items:
        assert texts[item.span.passage_id][item.span.start : item.span.end] == item.quote


@pytest.mark.parametrize(
    ("row", "expected"),
    [pytest.param(c.input, c.output, id=_rows_id(c.input)) for c in _EXTRACT_CANDIDATES],
)
def test_extract_candidates_matches_legacy_bridge(row: MaterialRow, expected: object) -> None:
    case_id, material_id, version, provider, passages = row
    new, new_dropped = new_ext.extract_candidates(case_id, material_id, version, provider, passages)
    assert oracle.encode(([vars_of(c) for c in new], new_dropped)) == expected


def vars_of(candidate: object) -> dict[str, object]:
    return {
        name: getattr(candidate, name)
        for name in (
            "id",
            "passage_id",
            "span",
            "quote",
            "suggested_category",
            "category_reason",
            "suggested_role",
            "role_reason",
        )
    }


def test_extract_candidates_blank_provider_falls_back_to_unknown() -> None:
    (case,) = oracle.load("extract-extract_candidates_blank_provider")
    new, new_dropped = new_ext.extract_candidates(*case.input)
    assert new
    assert oracle.encode(([vars_of(c) for c in new], new_dropped)) == case.output


_EVIDENCE_ID_CASES = oracle.load("extract-evidence_id")


@pytest.mark.parametrize("args", [c.input for c in _EVIDENCE_ID_CASES])
def test_evidence_id_matches_legacy(args: tuple[str, str, int, str, int, int]) -> None:
    expected = {c.input: c.output for c in _EVIDENCE_ID_CASES}[args]
    assert oracle.encode(new_evidence_id(*args)) == expected


def test_evidence_id_changes_with_every_location_part() -> None:
    base = ("c", "m", 1, "p", 0, 5)
    ids = {new_evidence_id(*base)}
    for index, value in enumerate(("c2", "m2", 2, "p2", 1, 6)):
        changed = list(base)
        changed[index] = value
        ids.add(new_evidence_id(*changed))  # type: ignore[arg-type]
    assert len(ids) == 7


@pytest.mark.parametrize("quote", [c.input for c in _SUGGEST_CASES])
def test_category_and_role_match_legacy(quote: str) -> None:
    got = (new_cat.suggest_category(quote), new_cat.suggest_role(quote))
    assert oracle.encode(got) == _SUGGEST[quote]


def _new_category_table(name: str) -> object:
    rules = new_cat.default_rules()

    def rows(items: object) -> list[tuple[object, ...]]:
        return [(r.key, r.label, r.pattern.pattern, r.pattern.flags) for r in items]  # type: ignore[attr-defined]

    tables: dict[str, object] = {
        "RULES_VERSION": new_cat.RULES_VERSION,
        "CATEGORY_KEYS": new_cat.CATEGORY_KEYS,
        "ROLE_KEYS": new_cat.ROLE_KEYS,
        "CATEGORY_RULES": rows(rules.categories),
        "ROLE_RULES": rows(rules.roles),
        "EVIDENCE_LABELS": new_cat.evidence_labels(),
    }
    return tables[name]


def test_category_tables_and_labels_match_legacy() -> None:
    cases = oracle.load("categorize-tables")
    assert {c.input for c in cases} == {
        "RULES_VERSION",
        "CATEGORY_KEYS",
        "ROLE_KEYS",
        "CATEGORY_RULES",
        "ROLE_RULES",
        "EVIDENCE_LABELS",
    }
    for case in cases:
        assert oracle.encode(_new_category_table(case.input)) == case.output, case.input


def test_suggestions_never_emit_other_and_reason_is_bounded() -> None:
    for quote in TRICKY_QUOTES + fixture_texts():
        key, _label, reason = new_cat.suggest_category(quote)
        assert key != "other"
        assert len(reason) <= new_cat.MAX_REASON_LENGTH or key == "uncategorized"
        assert key in new_cat.CATEGORY_KEYS
        assert new_cat.suggest_role(quote)[0] in new_cat.ROLE_KEYS


# --- spans -----------------------------------------------------------------------

_SPAN_CASES = oracle.load("extract-verify_quote_and_span_text")
_SPAN_VALIDATION = oracle.load("extract-span_validation")


@pytest.mark.parametrize("case", [c.input for c in _SPAN_CASES])
def test_verify_quote_and_span_text_match_legacy(case: tuple[str, int, str, int, int, str]) -> None:
    expected = {c.input: c.output for c in _SPAN_CASES}[case]
    material_id, version, passage_id, start, end, quote = case
    # Recorded against m/1 with passages p1 = "Hello world" and p2 = "😀a😀b".
    passages = (("p1", "Hello world"), ("p2", "😀a😀b"))
    new_material = NewMaterial(
        id="m",
        case_id="c",
        version=1,
        title="t",
        provider="p",
        date="",
        passages=tuple(NewPassage(i, t) for i, t in passages),
    )
    new_span = NewSpan(material_id, version, passage_id, start, end)
    got = {
        "verify_quote": oracle.encode(new_verify_quote(new_material, new_span, quote)),
        "span_text": oracle.outcome(lambda: new_span_text(new_material, new_span), message=False),
    }
    assert got == expected


@pytest.mark.parametrize(
    ("version", "start", "end"),
    [c.input for c in _SPAN_VALIDATION],
)
def test_span_validation_matches_legacy(version: int, start: int, end: int) -> None:
    expected = {c.input: c.output for c in _SPAN_VALIDATION}[(version, start, end)]
    assert expected == {"$error": "ValueError"}
    got = oracle.outcome(lambda: NewSpan("m", version, "p", start, end), message=False)
    assert got == expected


def test_span_boundary_one_character_is_valid() -> None:
    assert NewSpan("m", 1, "p", 0, 1).end == 1
    with pytest.raises(ValueError, match="start < end"):
        NewSpan("m", 1, "p", 1, 1)


def test_material_provider_rule_matches_legacy() -> None:
    (case,) = oracle.load("extract-material_provider_rule")
    assert case.output["$error"] == "ValueError"
    assert "provider must not be empty" in case.output["message"]
    with pytest.raises(ValueError, match="provider must not be empty"):
        NewMaterial(id="m", case_id="c", version=1, title="t", provider="  ", date="", passages=())
    assert NewMaterial("m", "c", 1, "t", " dr ", "", ()).provider == "dr"


def test_extract_evidence_drops_candidates_whose_quote_is_not_verbatim() -> None:
    material = _new_material(("c", "m", 1, "p", [("p1", "Mother says he sleeps late.")]))

    class Lying:
        name = "lying"

        def extract(self, material: NewMaterial) -> list[new_ext.EvidenceCandidate]:
            good = new_ext.RuleExtractor().extract(material)[0]
            repaired = new_ext.EvidenceCandidate(
                id="x", quote=good.quote + " ", span=good.span, paragraph=1
            )
            other = new_ext.EvidenceCandidate(
                id="y",
                quote=good.quote,
                span=NewSpan("m", 1, "missing", good.span.start, good.span.end),
                paragraph=1,
            )
            past_end = new_ext.EvidenceCandidate(
                id="z",
                quote=good.quote,
                span=NewSpan("m", 1, "p1", good.span.start, good.span.end + 5),
                paragraph=1,
            )
            return [good, repaired, other, past_end]

    result = new_ext.extract_evidence(Lying(), [material])
    assert [i.id for i in result.items] == ["m-v1-p1-s1"]
    assert result.dropped == 3


# --- performance guard (ported from tests/test_extract_perf.py) -------------------


def _perf_material(passages: list[NewPassage]) -> NewMaterial:
    return NewMaterial("perf", "perf-case", 1, "perf", "perf", "2026-11-24", tuple(passages))


def _many_passages(count: int) -> NewMaterial:
    return _perf_material(
        [NewPassage(f"p{i:05d}", f"Dr. Lee notes 7.5 hours for record {i}.") for i in range(count)]
    )


def _one_big_passage(target_bytes: int) -> NewMaterial:
    unit = "Dr. Lee notes 7.5 hours before bed. "
    return _perf_material([NewPassage("p00000", unit * (target_bytes // len(unit)))])


def test_extract_evidence_is_linear_on_many_passages() -> None:
    result = new_ext.extract_evidence(new_ext.RuleExtractor(), [_many_passages(50_000)])
    assert result.dropped == 0
    assert len(result.items) == 50_000


def test_extract_evidence_is_linear_on_one_large_passage() -> None:
    result = new_ext.extract_evidence(new_ext.RuleExtractor(), [_one_big_passage(2 * 1024 * 1024)])
    assert result.dropped == 0
    assert len(result.items) > 10_000


def test_extract_evidence_large_inputs_finish_quickly() -> None:
    start = time.perf_counter()
    new_ext.extract_evidence(new_ext.RuleExtractor(), [_many_passages(50_000)])
    new_ext.extract_evidence(new_ext.RuleExtractor(), [_one_big_passage(2 * 1024 * 1024)])
    elapsed = time.perf_counter() - start
    assert elapsed < 5, f"extract_evidence was too slow: {elapsed:.2f}s"


def test_extract_evidence_output_matches_small_sample() -> None:
    material = _perf_material(
        [
            NewPassage("p0", "Mother says he sleeps about 8 hours a night."),
            NewPassage("p1", "He walked 7.5 miles to school with Dr. Lee."),
            NewPassage("p2", "He stays up until 1 a.m. most nights."),
        ]
    )
    result = new_ext.extract_evidence(new_ext.RuleExtractor(), [material])
    assert result.dropped == 0
    assert [(i.quote, i.span.passage_id, i.span.start, i.span.end) for i in result.items] == [
        ("Mother says he sleeps about 8 hours a night", "p0", 0, 43),
        ("He walked 7.5 miles to school with Dr. Lee", "p1", 0, 42),
        ("He stays up until 1 a.m. most nights", "p2", 0, 36),
    ]
