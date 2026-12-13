"""Differential tests: domain extraction, spans, evidence ids and categories vs legacy.

Task 6.11, Requirements 10.2, 10.5. The legacy functions are imported inside the
tests only. No intended differences exist here, so there is no allowlist; any
mismatch is a bug in the new code.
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
from tests.next.domain_corpus import (
    TRICKY_PASSAGES,
    TRICKY_QUOTES,
    MaterialRow,
    fixture_materials,
    fixture_texts,
)

_ROWS: list[MaterialRow] = fixture_materials() + [
    ("tricky", f"t{i}", 1 + i % 3, "tester", passages) for i, passages in enumerate(TRICKY_PASSAGES)
]


def _legacy_material(row: MaterialRow) -> object:
    from psychtool.core.workspace import Material, Passage

    case_id, material_id, version, provider, passages = row
    return Material(
        id=material_id,
        case_id=case_id,
        version=version,
        title=material_id,
        provider=provider,
        date="",
        passages=[Passage(id=pid, text=text) for pid, text in passages],
    )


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


@pytest.mark.parametrize("row", _ROWS, ids=_rows_id)
def test_extract_evidence_matches_legacy(row: MaterialRow) -> None:
    from psychtool.core.extract import RuleExtractor, extract_evidence

    old = extract_evidence(RuleExtractor(), [_legacy_material(row)])  # type: ignore[list-item]
    new = new_ext.extract_evidence(new_ext.RuleExtractor(), [_new_material(row)])
    flatten_old = [
        (
            i.id,
            i.quote,
            i.paragraph,
            (i.span.material_id, i.span.material_version, i.span.passage_id),
            (i.span.start, i.span.end),
        )
        for i in old.items
    ]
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
    assert flatten_new == flatten_old
    assert new.dropped == old.dropped
    # Every kept quote is the verbatim slice of its passage (no repair).
    texts = {p[0]: p[1] for p in row[4]}
    for item in new.items:
        assert texts[item.span.passage_id][item.span.start : item.span.end] == item.quote


@pytest.mark.parametrize("row", _ROWS, ids=_rows_id)
def test_extract_candidates_matches_legacy_bridge(row: MaterialRow) -> None:
    from psychtool_next.adapters import legacy_core

    case_id, material_id, version, provider, passages = row
    old, old_dropped = legacy_core.extract_candidates(
        case_id, material_id, version, provider, passages
    )
    new, new_dropped = new_ext.extract_candidates(case_id, material_id, version, provider, passages)
    assert [vars_of(c) for c in new] == [vars_of(c) for c in old]
    assert new_dropped == old_dropped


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
    from psychtool_next.adapters import legacy_core

    args = ("c", "m", 1, "   ", [("p1", "A long enough sentence here.")])
    new, new_dropped = new_ext.extract_candidates(*args)
    old, old_dropped = legacy_core.extract_candidates(*args)
    assert new
    assert [vars_of(c) for c in new] == [vars_of(c) for c in old]
    assert new_dropped == old_dropped


@pytest.mark.parametrize(
    "args",
    [
        ("case-a001", "m1", 1, "p001", 0, 10),
        ("", "", 1, "", 0, 1),
        ("c", "m", 2, "p\x1f", 5, 99),
        ("案例", "材料", 3, "段", 0, 4),
    ],
)
def test_evidence_id_matches_legacy(args: tuple[str, str, int, str, int, int]) -> None:
    from psychtool.core.evidence_store import evidence_id

    assert new_evidence_id(*args) == evidence_id(*args)


def test_evidence_id_changes_with_every_location_part() -> None:
    base = ("c", "m", 1, "p", 0, 5)
    ids = {new_evidence_id(*base)}
    for index, value in enumerate(("c2", "m2", 2, "p2", 1, 6)):
        changed = list(base)
        changed[index] = value
        ids.add(new_evidence_id(*changed))  # type: ignore[arg-type]
    assert len(ids) == 7


@pytest.mark.parametrize("quote", TRICKY_QUOTES + fixture_texts())
def test_category_and_role_match_legacy(quote: str) -> None:
    from psychtool.core.categorize import suggest_category, suggest_role

    assert new_cat.suggest_category(quote) == suggest_category(quote)
    assert new_cat.suggest_role(quote) == suggest_role(quote)


def test_category_tables_and_labels_match_legacy() -> None:
    from psychtool.core import categorize as old
    from psychtool_next.adapters import legacy_core

    assert new_cat.RULES_VERSION == old.RULES_VERSION
    assert new_cat.CATEGORY_KEYS == old.CATEGORY_KEYS
    assert new_cat.ROLE_KEYS == old.ROLE_KEYS
    old_rules, new_rules = old.default_rules(), new_cat.default_rules()
    assert [(r.key, r.label, r.pattern.pattern, r.pattern.flags) for r in new_rules.categories] == [
        (r.key, r.label, r.pattern.pattern, r.pattern.flags) for r in old_rules.categories
    ]
    assert [(r.key, r.label, r.pattern.pattern, r.pattern.flags) for r in new_rules.roles] == [
        (r.key, r.label, r.pattern.pattern, r.pattern.flags) for r in old_rules.roles
    ]
    assert new_cat.evidence_labels() == legacy_core.evidence_labels()


def test_suggestions_never_emit_other_and_reason_is_bounded() -> None:
    for quote in TRICKY_QUOTES + fixture_texts():
        key, _label, reason = new_cat.suggest_category(quote)
        assert key != "other"
        assert len(reason) <= new_cat.MAX_REASON_LENGTH or key == "uncategorized"
        assert key in new_cat.CATEGORY_KEYS
        assert new_cat.suggest_role(quote)[0] in new_cat.ROLE_KEYS


# --- spans -----------------------------------------------------------------------


_SPAN_CASES: list[tuple[str, int, str, int, int, str]] = [
    # (material_id, version, passage_id, start, end, quote) against m/1/p1 = "Hello world"
    ("m", 1, "p1", 0, 5, "Hello"),
    ("m", 1, "p1", 6, 11, "world"),  # end boundary == len(text)
    ("m", 1, "p1", 6, 12, "world!"),  # end past the text
    ("m", 1, "p1", 0, 11, "Hello world"),
    ("m", 1, "p1", 0, 5, "hello"),  # case differs
    ("m", 1, "p1", 0, 5, ""),  # empty quote
    ("m", 1, "p1", 0, 5, "Hello "),
    ("m", 2, "p1", 0, 5, "Hello"),  # wrong version
    ("x", 1, "p1", 0, 5, "Hello"),  # wrong material
    ("m", 1, "nope", 0, 5, "Hello"),  # unknown passage
    ("m", 1, "p2", 0, 3, "астр"[:3]),
    ("m", 1, "p2", 0, 4, "😀a😀b"),  # code points, not UTF-16 units
    ("m", 1, "p2", 1, 3, "a😀"),
]


@pytest.mark.parametrize("case", _SPAN_CASES)
def test_verify_quote_and_span_text_match_legacy(case: tuple[str, int, str, int, int, str]) -> None:
    from psychtool.core.spans import Span, span_text, verify_quote
    from psychtool.core.workspace import Material, Passage

    material_id, version, passage_id, start, end, quote = case
    passages = (("p1", "Hello world"), ("p2", "😀a😀b"))
    old_material = Material(
        id="m",
        case_id="c",
        version=1,
        title="t",
        provider="p",
        date="",
        passages=[Passage(id=i, text=t) for i, t in passages],
    )
    new_material = NewMaterial(
        id="m",
        case_id="c",
        version=1,
        title="t",
        provider="p",
        date="",
        passages=tuple(NewPassage(i, t) for i, t in passages),
    )
    old_span = Span(
        material_id=material_id,
        material_version=version,
        passage_id=passage_id,
        start=start,
        end=end,
    )
    new_span = NewSpan(material_id, version, passage_id, start, end)
    assert new_verify_quote(new_material, new_span, quote) == verify_quote(
        old_material, old_span, quote
    )
    try:
        expected: object = span_text(old_material, old_span)
    except (ValueError, IndexError) as error:
        expected = type(error)
    try:
        actual: object = new_span_text(new_material, new_span)
    except (ValueError, IndexError) as error:
        actual = type(error)
    assert actual == expected


@pytest.mark.parametrize(
    ("version", "start", "end"),
    [(0, 0, 1), (-1, 0, 1), (1, -1, 3), (1, 3, 3), (1, 4, 3), (1, 0, 0), (1, 2, -1)],
)
def test_span_validation_matches_legacy(version: int, start: int, end: int) -> None:
    from psychtool.core.spans import Span

    with pytest.raises(ValueError, match=r".*"):
        Span(material_id="m", material_version=version, passage_id="p", start=start, end=end)
    with pytest.raises(ValueError, match=r".*"):
        NewSpan("m", version, "p", start, end)


def test_span_boundary_one_character_is_valid() -> None:
    assert NewSpan("m", 1, "p", 0, 1).end == 1
    with pytest.raises(ValueError, match="start < end"):
        NewSpan("m", 1, "p", 1, 1)


def test_material_provider_rule_matches_legacy() -> None:
    from psychtool.core.workspace import Material

    with pytest.raises(ValueError, match="provider must not be empty"):
        Material(id="m", case_id="c", title="t", provider="  ", date="", passages=[])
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
