"""One-time recorder for the Oracle_Fixtures (casemoor-rename task 3.1, R3.1, R3.2).

Run once while the legacy ``psychtool`` package still exists::

    .venv\\Scripts\\python -B -m tests.oracle_record

It calls the same legacy functions on the same corpora the differential tests used
(``tests/next/domain_corpus.py``, ``fixtures/``, the ADR 0021 phrases, the curated
tricky inputs) and writes ``tests/fixtures/oracle/<area>-<function>.json``. The
encoding is in ``tests/next/oracle_fixtures.py``. The output is deterministic, so a
second run must leave every file byte-identical. This file and its legacy imports are
deleted together with ``psychtool/`` in task 3.3. No differential test imports it.
"""

from __future__ import annotations

import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from psychtool.core import categorize as old_cat
from psychtool.core import citecheck as old_cc
from psychtool.core import dimensions as old_dim
from psychtool.core import protected as old_prot
from psychtool.core import redact as old_red
from psychtool.core.categorize import default_rules, suggest_category, suggest_role
from psychtool.core.citecheck import DraftSentence, SentenceEvidence, citecheck_text
from psychtool.core.evidence_store import evidence_id as old_evidence_id
from psychtool.core.extract import RuleExtractor, extract_evidence
from psychtool.core.redact import find_identifiers, gate_pii, redact_text
from psychtool.core.report_templates import (
    is_clinician_authored_section,
    list_templates,
    load_template,
    manifest_as_dict,
)
from psychtool.core.spans import Span, span_text, verify_quote
from psychtool.core.workspace import Material, Passage
from psychtool_next.domain import citecheck as new_cc
from psychtool_next.domain.extract import RuleExtractor as NewRuleExtractor
from psychtool_next.domain.material import Material as NewMaterial
from psychtool_next.domain.material import Passage as NewPassage

from tests.next import oracle_fixtures as fx
from tests.next import test_domain_citecheck_differential as cc_corpus
from tests.next import test_domain_report_templates_differential as tpl_corpus
from tests.next.domain_corpus import (
    IDENTIFIER_TEXTS,
    NAME_SETS,
    PROTECTED_TEXTS,
    TRICKY_PASSAGES,
    TRICKY_QUOTES,
    MaterialRow,
    fixture_materials,
    fixture_texts,
)
from tests.next.test_domain_extract_differential import vars_of

Cases = list[fx.Case]

# --- legacy wrappers (moved here from tests/next/legacy_oracle.py) ------------------


@dataclass(frozen=True, slots=True)
class CandidateEvidence:
    id: str
    passage_id: str
    span: tuple[int, int]
    quote: str
    suggested_category: str
    category_reason: str
    suggested_role: str
    role_reason: str


def extract_candidates(
    case_id: str,
    material_id: str,
    version: int,
    provider: str,
    passages: Sequence[tuple[str, str]],
) -> tuple[list[CandidateEvidence], int]:
    material = Material(
        id=material_id,
        case_id=case_id,
        version=version,
        title=material_id,
        provider=provider.strip() or "unknown",
        date="",
        passages=[Passage(id=pid, text=text) for pid, text in passages],
    )
    result = extract_evidence(RuleExtractor(), [material])
    rules = default_rules()
    out: list[CandidateEvidence] = []
    for item in result.items:
        span = item.span
        category, _label, category_reason = suggest_category(item.quote, rules)
        role, _role_label, role_reason = suggest_role(item.quote, rules)
        out.append(
            CandidateEvidence(
                id=old_evidence_id(
                    case_id,
                    span.material_id,
                    span.material_version,
                    span.passage_id,
                    span.start,
                    span.end,
                ),
                passage_id=span.passage_id,
                span=(span.start, span.end),
                quote=item.quote,
                suggested_category=category,
                category_reason=category_reason,
                suggested_role=role,
                role_reason=role_reason,
            )
        )
    return out, int(result.dropped)


def evidence_labels() -> tuple[dict[str, str], dict[str, str]]:
    rules = default_rules()
    categories = {rule.key: rule.label for rule in rules.categories}
    categories["uncategorized"] = "Uncategorized"
    categories["other"] = "Other"
    roles = {rule.key: rule.label for rule in rules.roles}
    roles["to_confirm"] = "To confirm"
    return categories, roles


def mask_for_egress(
    text: str, known_names: Sequence[str]
) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    masked, token_map = redact_text(text, known_names=tuple(known_names))
    categories: set[str] = set()
    for token in token_map:
        if token.startswith("[[") and token.endswith("]]"):
            categories.add(token[2:-2].rsplit("_", 1)[0].lower())
    residual = tuple(sorted({str(f["category"]) for f in find_identifiers(masked)}))
    return masked, tuple(sorted(categories)), residual


def output_categories(text: str, known_names: Sequence[str]) -> list[str]:
    return sorted({str(f["category"]) for f in gate_pii(text, known_names=tuple(known_names))})


@dataclass(frozen=True, slots=True)
class OldSentence:
    sentence_id: str
    ordinal: int
    text: str
    evidence_ids: tuple[str, ...]
    state: str


def _draft(sentence: Sequence[object]) -> DraftSentence:
    sentence_id, ordinal, text, evidence_ids, state = sentence
    return DraftSentence(
        sentence_id=sentence_id,  # type: ignore[arg-type]
        ordinal=ordinal,  # type: ignore[arg-type]
        text=text,  # type: ignore[arg-type]
        evidence_ids=list(evidence_ids),  # type: ignore[call-overload]
        state=state,  # type: ignore[arg-type]
    )


def _verdict_view(result: object) -> tuple[object, ...]:
    """Same shape as ``test_domain_citecheck_differential.verdict_view``."""
    sentences = tuple(
        (s.sentence_id, s.ordinal, s.text, tuple(s.evidence_ids), s.state)  # type: ignore[attr-defined]
        for s in result.sentences  # type: ignore[attr-defined]
    )
    return (sentences, bool(result.blocked), result.detail)  # type: ignore[attr-defined]


def cite_check_view(inp: Mapping[str, object], evidence: Mapping[str, str]) -> tuple[object, ...]:
    """Run legacy ``citecheck_text`` on a recorded input and return the verdict view."""
    if inp["fixture_evidence"]:
        used: Mapping[str, str] = evidence
        known = list(evidence)
    else:
        used = inp["evidence"]  # type: ignore[assignment]
        known = list(inp["known"])  # type: ignore[call-overload]
    provided = inp["provided"]
    result = citecheck_text(
        section_id=inp["section_id"],  # type: ignore[arg-type]
        text=inp["text"],  # type: ignore[arg-type]
        evidence=[SentenceEvidence(evidence_id=k, quote=v) for k, v in used.items()],
        existing_sentences=[_draft(s) for s in inp["existing"]],  # type: ignore[attr-defined]
        uploaded_texts=list(inp["uploaded"]),  # type: ignore[call-overload]
        sentences=None if provided is None else [_draft(s) for s in provided],  # type: ignore[attr-defined]
        clinician_authored=inp["clinician_authored"],  # type: ignore[arg-type]
        title=inp["title"],  # type: ignore[arg-type]
        strict_evidence=provided is not None,
        known_evidence_ids=known,
    )
    return _verdict_view(result)


# --- corpora that only the legacy comparison used -----------------------------------

_ROWS: list[MaterialRow] = fixture_materials() + [
    ("tricky", f"t{i}", 1 + i % 3, "tester", passages) for i, passages in enumerate(TRICKY_PASSAGES)
]

_SPAN_CASES: list[tuple[str, int, str, int, int, str]] = [
    # (material_id, version, passage_id, start, end, quote) against m/1/p1 = "Hello world"
    ("m", 1, "p1", 0, 5, "Hello"),
    ("m", 1, "p1", 6, 11, "world"),
    ("m", 1, "p1", 6, 12, "world!"),
    ("m", 1, "p1", 0, 11, "Hello world"),
    ("m", 1, "p1", 0, 5, "hello"),
    ("m", 1, "p1", 0, 5, ""),
    ("m", 1, "p1", 0, 5, "Hello "),
    ("m", 2, "p1", 0, 5, "Hello"),
    ("x", 1, "p1", 0, 5, "Hello"),
    ("m", 1, "nope", 0, 5, "Hello"),
    ("m", 1, "p2", 0, 3, "астр"[:3]),
    ("m", 1, "p2", 0, 4, "😀a😀b"),
    ("m", 1, "p2", 1, 3, "a😀"),
]
_SPAN_VALIDATION = [(0, 0, 1), (-1, 0, 1), (1, -1, 3), (1, 3, 3), (1, 4, 3), (1, 0, 0), (1, 2, -1)]
_EVIDENCE_ID_ARGS = [
    ("case-a001", "m1", 1, "p001", 0, 10),
    ("", "", 1, "", 0, 1),
    ("c", "m", 2, "p\x1f", 5, 99),
    ("案例", "材料", 3, "段", 0, 4),
]
_BLANK_PROVIDER_ARGS = ("c", "m", 1, "   ", [("p1", "A long enough sentence here.")])

_FILTER_TEXTS: list[list[str]] = [
    [],
    ["fine one", "fine two"],
    ["the norm table", "fine two"],
    ["fine one", "原题", "fine three", "scoring rules", "fine five"],
    ["常模", "评分标准"],
    ["Ｎｏｒｍ　ｔａｂｌｅ", "ok"],
]
_ZERO_WIDTH_ALLOWLIST_TEXT = "n\u200borm table"  # legacy lets it through (intended difference)
_PROTECTED_NAMES = (
    "PROTECTED_CONTENT_REASON",
    "PROTECTED_CHECK_FAILED_REASON",
    "PROTECTED_CONTENT_MESSAGE",
    "PROTECTED_CHECK_FAILED_MESSAGE",
)
_PROTECTED_REASONS = ("PROTECTED_CONTENT_REASON", "PROTECTED_CHECK_FAILED_REASON")

_CITE_CONSTANTS = (
    "RECOMMENDATION_STEMS",
    "RECOMMENDATION_SHOULD_PATTERNS",
    "RECOMMENDATION_PHRASES",
    "DRAFT_DIAGNOSIS_PHRASES",
    "DISCLAIMER_PHRASE",
    "SUMMARY_DRAFT_REASON",
    "DRAFT_FILTER_REASON",
)
_MAKE_ID_ARGS = ((1, "a"), (2, "b c"), (30, "好的。"))
_SUMMARY_ARGS = (("summary", None), ("x", " Summary "), ("x", ""), ("x", None))
_CLINICIAN_IDS = ("clinical_impressions", "recommendations", "summary", "history", "")

_PROVIDED_EVIDENCE = {"ev1": "The teacher notes the client looks out the window."}
_PROVIDED_CASES: list[tuple[tuple[object, ...], ...]] = [
    (("ignored", 1, "  A claimed sentence.  ", (), "verified"),),
    (("x", 1, "Cited one.", ("ev1", "ev1", "ev_old"), "verified"),),
    (("x", 5, "Mine.", (), "my_judgment"),),
    (("a", 1, "First.", ("ev1",), "needs_review"), ("b", 2, "Second.", (), "unverified")),
    (),
]
_PROVIDED_BAD = [
    (("x", 1, "Cited.", ("unknown",), "needs_review"),),
    (("x", 1, "   ", (), "needs_review"),),
    (("x", 1, "", (), "needs_review"),),
]


def _fixture_drafts() -> list[str]:
    drafts = []
    for _case, _mid, _ver, _prov, passages in fixture_materials():
        texts = [text for _pid, text in passages]
        drafts.append(" ".join(texts[:3]))
        drafts.append(texts[0] + " An unrelated unsourced sentence follows here.")
    return drafts


def _evidence_map() -> dict[str, str]:
    """Evidence of the fixture materials, sorted by id so JSON key order cannot matter."""
    out: dict[str, str] = {}
    for case_id, material_id, version, provider, passages in fixture_materials():
        material = NewMaterial(
            id=material_id,
            case_id=case_id,
            version=version,
            title=material_id,
            provider=provider or "unknown",
            date="",
            passages=tuple(NewPassage(id=p, text=t) for p, t in passages),
        )
        for cand in NewRuleExtractor().extract(material):
            out[cand.id] = cand.quote
    return dict(sorted(out.items()))


def _cite_input(
    text: str,
    *,
    section_id: str = "history",
    title: str = "History",
    clinician: bool = False,
    fixture_evidence: bool = False,
    evidence: dict[str, str] | None = None,
    known: tuple[str, ...] = (),
    existing: tuple[tuple[object, ...], ...] = (),
    uploaded: tuple[str, ...] = (),
    provided: tuple[tuple[object, ...], ...] | None = None,
) -> dict[str, object]:
    return {
        "section_id": section_id,
        "title": title,
        "text": text,
        "clinician_authored": clinician,
        "fixture_evidence": fixture_evidence,
        "evidence": evidence,
        "known": known,
        "existing": existing,
        "uploaded": uploaded,
        "provided": provided,
    }


# --- recorders: one per fixture file ------------------------------------------------


def rec_check_draft_text() -> Cases:
    cases: Cases = []
    for uploaded in cc_corpus.UPLOADED_VARIANTS:
        for section_id, title, clinician in cc_corpus.SECTIONS:
            for text in cc_corpus.ALL_TEXTS:
                inp = {
                    "section_id": section_id,
                    "title": title,
                    "clinician_authored": clinician,
                    "uploaded_texts": uploaded,
                    "text": text,
                }
                out = fx.outcome(
                    lambda s=section_id, t=text, u=uploaded, c=clinician, ti=title: (
                        old_cc.check_draft_text(s, t, u, clinician_authored=c, title=ti)
                    )
                )
                cases.append(fx.Case(inp, out))
    return cases


def rec_recommendation_fragment() -> Cases:
    return [
        fx.Case(t, fx.outcome(lambda t=t: old_cc._recommendation_fragment(t)))
        for t in cc_corpus.ALL_TEXTS
    ]


def rec_diagnostic_fragment() -> Cases:
    return [
        fx.Case(
            {"text": t, "uploaded_texts": u},
            fx.outcome(lambda t=t, u=u: old_cc._diagnostic_fragment(t, u)),
        )
        for t in cc_corpus.ALL_TEXTS
        for u in cc_corpus.UPLOADED_VARIANTS
    ]


def rec_cite_constants() -> Cases:
    cases: Cases = [fx.Case(n, fx.encode(getattr(old_cc, n))) for n in _CITE_CONSTANTS]
    cases.append(fx.Case("REFERRAL_PATTERN", fx.encode(old_cc._RECOMMENDATION_REFERRAL_RE.pattern)))
    legacy_patterns = (*old_dim._CRITERION_PATTERNS, *old_dim._BLOCKED_NAME_TOKENS)
    cases.append(
        fx.Case(
            "CRITERION_PATTERNS", fx.encode([(p.pattern, p.flags) for p in legacy_patterns])
        )
    )
    return cases


def rec_split_draft_sentences() -> Cases:
    return [fx.Case(t, fx.encode(old_cc.split_draft_sentences(t))) for t in cc_corpus.ALL_TEXTS]


def rec_make_sentence_id() -> Cases:
    return [
        fx.Case((ordinal, text), fx.encode(old_cc.make_sentence_id("history", ordinal, text)))
        for ordinal, text in _MAKE_ID_ARGS
    ]


def rec_is_summary_section() -> Cases:
    return [
        fx.Case(args, fx.encode(old_cc.is_summary_section(*args))) for args in _SUMMARY_ARGS
    ]


def rec_is_clinician_authored_section_id() -> Cases:
    return [fx.Case(s, fx.encode(old_cc.is_clinician_authored_section_id(s))) for s in _CLINICIAN_IDS]


def rec_evidence_map() -> Cases:
    return [fx.Case(None, fx.encode(_evidence_map()))]


def rec_cite_check_from_text() -> Cases:
    evidence = _evidence_map()
    assert len(evidence) > 10
    cases: Cases = []
    for section_id, title, clinician in cc_corpus.SECTIONS:
        for text in cc_corpus.ALL_TEXTS + tuple(_fixture_drafts()):
            inp = _cite_input(
                text,
                section_id=section_id,
                title=title or "",
                clinician=clinician,
                fixture_evidence=True,
            )
            cases.append(fx.Case(inp, fx.encode(cite_check_view(inp, evidence))))
    return cases


def rec_cite_check_fixture_drafts() -> Cases:
    evidence = _evidence_map()
    cases: Cases = []
    for text in _fixture_drafts():
        inp = _cite_input(text, fixture_evidence=True)
        cases.append(fx.Case(inp, fx.encode(cite_check_view(inp, evidence))))
    return cases


def rec_cite_check_existing() -> Cases:
    evidence = _evidence_map()
    quote = next(iter(evidence.values()))
    ev_id = next(iter(evidence))
    text = f"{quote}. The client is one of the most outgoing students in the class."
    first = new_cc.split_draft_sentences(text)
    cases: Cases = []
    for state in ("verified", "my_judgment", "needs_review", "unverified"):
        for ids in ((ev_id,), (), ("other",)):
            existing = tuple(
                (new_cc.make_sentence_id("history", n, s), n, s, ids, state)
                for n, s in enumerate(first, start=1)
            )
            inp = _cite_input(text, fixture_evidence=True, existing=existing)
            cases.append(fx.Case(inp, fx.encode(cite_check_view(inp, evidence))))
    renamed = (("old-id", 2, first[1], (), "my_judgment"),)  # matched by (ordinal, text)
    inp = _cite_input(text, fixture_evidence=True, existing=renamed)
    cases.append(fx.Case(inp, fx.encode(cite_check_view(inp, evidence))))
    return cases


def rec_cite_check_provided() -> Cases:
    known = ("ev1", "ev_old")
    cases: Cases = []
    for provided in _PROVIDED_CASES:
        inp = _cite_input(
            "A claimed sentence. Cited one.",
            evidence=_PROVIDED_EVIDENCE,
            known=known,
            provided=provided,
        )
        cases.append(fx.Case(inp, fx.encode(cite_check_view(inp, {}))))
    return cases


def rec_cite_check_provided_errors() -> Cases:
    cases: Cases = []
    for provided in _PROVIDED_BAD:
        inp = _cite_input("t", evidence=_PROVIDED_EVIDENCE, known=("ev1",), provided=provided)
        cases.append(fx.Case(inp, fx.outcome(lambda inp=inp: cite_check_view(inp, {}))))
    return cases


def rec_draft_sentence_ordinal() -> Cases:
    return [fx.Case(0, fx.outcome(lambda: DraftSentence(sentence_id="x", ordinal=0, text="t")))]


def rec_extract_evidence() -> Cases:
    cases: Cases = []
    for row in _ROWS:
        case_id, material_id, version, provider, passages = row
        material = Material(
            id=material_id,
            case_id=case_id,
            version=version,
            title=material_id,
            provider=provider,
            date="",
            passages=[Passage(id=pid, text=text) for pid, text in passages],
        )
        old = extract_evidence(RuleExtractor(), [material])
        items = [
            (
                i.id,
                i.quote,
                i.paragraph,
                (i.span.material_id, i.span.material_version, i.span.passage_id),
                (i.span.start, i.span.end),
            )
            for i in old.items
        ]
        cases.append(fx.Case(row, fx.encode({"items": items, "dropped": old.dropped})))
    return cases


def _candidates_output(row: tuple[object, ...]) -> object:
    old, dropped = extract_candidates(*row)  # type: ignore[arg-type]
    return fx.encode(([vars_of(c) for c in old], dropped))


def rec_extract_candidates() -> Cases:
    return [fx.Case(row, _candidates_output(row)) for row in _ROWS]


def rec_extract_candidates_blank_provider() -> Cases:
    return [fx.Case(_BLANK_PROVIDER_ARGS, _candidates_output(_BLANK_PROVIDER_ARGS))]


def rec_evidence_id() -> Cases:
    return [fx.Case(a, fx.encode(old_evidence_id(*a))) for a in _EVIDENCE_ID_ARGS]


def rec_suggest_category_and_role() -> Cases:
    return [
        fx.Case(q, fx.encode((suggest_category(q), suggest_role(q))))
        for q in TRICKY_QUOTES + fixture_texts()
    ]


def rec_categorize_tables() -> Cases:
    rules = old_cat.default_rules()

    def rule_rows(items: Sequence[object]) -> list[tuple[object, ...]]:
        return [(r.key, r.label, r.pattern.pattern, r.pattern.flags) for r in items]  # type: ignore[attr-defined]

    values: dict[str, object] = {
        "RULES_VERSION": old_cat.RULES_VERSION,
        "CATEGORY_KEYS": old_cat.CATEGORY_KEYS,
        "ROLE_KEYS": old_cat.ROLE_KEYS,
        "CATEGORY_RULES": rule_rows(rules.categories),
        "ROLE_RULES": rule_rows(rules.roles),
        "EVIDENCE_LABELS": evidence_labels(),
    }
    return [fx.Case(name, fx.encode(value)) for name, value in values.items()]


def rec_verify_quote_and_span_text() -> Cases:
    passages = (("p1", "Hello world"), ("p2", "😀a😀b"))
    material = Material(
        id="m",
        case_id="c",
        version=1,
        title="t",
        provider="p",
        date="",
        passages=[Passage(id=i, text=t) for i, t in passages],
    )
    cases: Cases = []
    for case in _SPAN_CASES:
        material_id, version, passage_id, start, end, quote = case
        span = Span(
            material_id=material_id,
            material_version=version,
            passage_id=passage_id,
            start=start,
            end=end,
        )
        out = {  # already encoded pieces; do not encode the whole again
            "verify_quote": fx.encode(verify_quote(material, span, quote)),
            "span_text": fx.outcome(lambda s=span: span_text(material, s), message=False),
        }
        cases.append(fx.Case(case, out))
    return cases


def rec_span_validation() -> Cases:
    return [
        fx.Case(
            args,
            fx.outcome(
                lambda a=args: Span(
                    material_id="m", material_version=a[0], passage_id="p", start=a[1], end=a[2]
                ),
                message=False,
            ),
        )
        for args in _SPAN_VALIDATION
    ]


def rec_material_provider_rule() -> Cases:
    call = lambda: Material(id="m", case_id="c", title="t", provider="  ", date="", passages=[])  # noqa: E731
    return [fx.Case("  ", fx.outcome(call))]


def rec_is_protected() -> Cases:
    return [fx.Case(t, fx.encode(old_prot.is_protected(t))) for t in PROTECTED_TEXTS + fixture_texts()]


def rec_find_protected() -> Cases:
    texts = PROTECTED_TEXTS + fixture_texts()
    return [
        fx.Case(texts, fx.encode(old_prot.find_protected(texts))),
        fx.Case([], fx.encode(old_prot.find_protected([]))),
    ]


def rec_filter_protected_passages() -> Cases:
    cases: Cases = []
    for texts in _FILTER_TEXTS:
        passages = [Passage(id=f"q{i}", text=t) for i, t in enumerate(texts, start=1)]
        kept, count, digest = old_prot.filter_protected_passages(passages)
        cases.append(fx.Case(texts, fx.encode(([(p.id, p.text) for p in kept], count, digest))))
    return cases


def rec_protected_vocabulary() -> Cases:
    cases: Cases = [fx.Case(("constant", n), fx.encode(getattr(old_prot, n))) for n in _PROTECTED_NAMES]
    for name in _PROTECTED_REASONS:
        reason = getattr(old_prot, name)
        cases.append(fx.Case(("error_str", name), fx.encode(str(old_prot.ProtectedContentError(reason)))))
    return cases


def rec_protected_zero_width_allowlist() -> Cases:
    return [fx.Case(_ZERO_WIDTH_ALLOWLIST_TEXT, fx.encode(old_prot.is_protected(_ZERO_WIDTH_ALLOWLIST_TEXT)))]


_ALL_IDENTIFIER_TEXTS = IDENTIFIER_TEXTS + fixture_texts()


def _per_name(names: tuple[str, ...]) -> list[tuple[tuple[str, ...], str]]:
    return [(names, text) for text in _ALL_IDENTIFIER_TEXTS]


def rec_redact_text() -> Cases:
    cases: Cases = []
    for names in NAME_SETS:
        for text in _ALL_IDENTIFIER_TEXTS:
            masked, token_map = redact_text(text, known_names=names)
            cases.append(fx.Case({"names": names, "text": text}, fx.encode((masked, token_map))))
    return cases


def rec_find_identifiers() -> Cases:
    return [
        fx.Case({"names": n, "text": t}, fx.encode(find_identifiers(t, known_names=n)))
        for n, t in (p for names in NAME_SETS for p in _per_name(names))
    ]


def rec_gate_pii() -> Cases:
    return [
        fx.Case({"names": n, "text": t}, fx.encode(gate_pii(t, known_names=n)))
        for n, t in (p for names in NAME_SETS for p in _per_name(names))
    ]


def rec_restore_text() -> Cases:
    cases: Cases = []
    for names in NAME_SETS:
        for text in _ALL_IDENTIFIER_TEXTS:
            masked, token_map = redact_text(text, known_names=names)
            ordered = dict(sorted(token_map.items()))  # the fixture stores keys sorted
            inp = {"names": names, "text": masked, "token_map": ordered}
            cases.append(fx.Case(inp, fx.encode(old_red.restore_text(masked, ordered))))
    return cases


def rec_redact_parts() -> Cases:
    parts = list(_ALL_IDENTIFIER_TEXTS[:12])
    cases: Cases = []
    for names in NAME_SETS:
        for p in (parts, []):
            cases.append(
                fx.Case({"names": names, "parts": p}, fx.encode(old_red.redact_parts(p, known_names=names)))
            )
    return cases


def rec_redact_tables() -> Cases:
    values: dict[str, object] = {
        "SAFE_HARBOR_18": old_red.SAFE_HARBOR_18,
        "IDENTIFIER_KINDS": old_red.IDENTIFIER_KINDS,
        "COMPILED": [(k, p.pattern, p.flags) for k, p in old_red._COMPILED],
    }
    return [fx.Case(name, fx.encode(value)) for name, value in values.items()]


def rec_mask_for_egress() -> Cases:
    return [
        fx.Case({"names": n, "text": t}, fx.encode(mask_for_egress(t, n)))
        for names in NAME_SETS
        for n, t in _per_name(names)
    ]


def rec_output_categories() -> Cases:
    return [
        fx.Case({"names": n, "text": t}, fx.encode(output_categories(t, n)))
        for names in NAME_SETS
        for n, t in _per_name(names)
    ]


def _template_view(template: object) -> dict[str, object]:
    return {
        "manifest": manifest_as_dict(template),  # type: ignore[arg-type]
        "files": (template.source_snapshot, template.markdown_file),  # type: ignore[attr-defined]
        "section_ids": [s.id for s in template.sections],  # type: ignore[attr-defined]
        "clinician_authored": [is_clinician_authored_section(s) for s in template.sections],  # type: ignore[attr-defined]
        "review_gates": [s.review_gate for s in template.sections],  # type: ignore[attr-defined]
    }


def rec_load_template_real() -> Cases:
    return [fx.Case("intake-report", fx.encode(_template_view(load_template("intake-report"))))]


def rec_list_templates() -> Cases:
    return [fx.Case(None, fx.encode([manifest_as_dict(t) for t in list_templates()]))]


def rec_load_template_unknown() -> Cases:
    return [
        fx.Case(tid, fx.outcome(lambda tid=tid: load_template(tid)))
        for tid in ("nope", "../intake-report", "")
    ]


def _mutated_dir(tmp: Path, name: str) -> Path:
    directory = tpl_corpus._copy_templates(tmp)
    tpl_corpus._edit(directory, tpl_corpus._MUTATIONS[name])
    return directory


def rec_manifest_mutations() -> Cases:
    cases: Cases = []
    for name in sorted(tpl_corpus._MUTATIONS):
        with tempfile.TemporaryDirectory() as tmp:
            directory = _mutated_dir(Path(tmp), name)
            try:
                template = load_template("intake-report", templates_dir=directory)
            except ValueError:
                out: object = {"result": "error", "kind": "ValueError"}
            else:
                out = {"result": "ok", "manifest": fx.encode(manifest_as_dict(template))}
        cases.append(fx.Case(name, out))
    return cases


def rec_manifest_error_messages() -> Cases:
    cases: Cases = []
    for name in (
        "duplicate_section_ids",
        "duplicate_field_ids",
        "undeclared_placeholder",
        "unused_field",
        "missing_section_marker",
    ):
        with tempfile.TemporaryDirectory() as tmp:
            directory = _mutated_dir(Path(tmp), name)
            out = fx.outcome(lambda d=directory: load_template("intake-report", templates_dir=d))
        cases.append(fx.Case(name, out))
    return cases


def rec_missing_companion_file() -> Cases:
    cases: Cases = []
    for missing in ("Intake Report Template.md", "Intake Report Template.txt"):
        with tempfile.TemporaryDirectory() as tmp:
            directory = tpl_corpus._copy_templates(Path(tmp))
            (directory / missing).unlink()
            out = fx.outcome(lambda d=directory: load_template("intake-report", templates_dir=d))
        cases.append(fx.Case(missing, out))
    return cases


def rec_invalid_manifest_json() -> Cases:
    cases: Cases = []
    for body in ("{not json", "[]", ""):
        with tempfile.TemporaryDirectory() as tmp:
            directory = tpl_corpus._copy_templates(Path(tmp))
            (directory / "intake-report.template.json").write_text(body, encoding="utf-8")
            out = fx.outcome(
                lambda d=directory: load_template("intake-report", templates_dir=d), message=False
            )
        cases.append(fx.Case(body, out))
    return cases


# area-function -> (logical function name, recorder)
RECORDERS: dict[str, tuple[str, Callable[[], Cases]]] = {
    "citecheck-check_draft_text": ("citecheck.check_draft_text", rec_check_draft_text),
    "citecheck-recommendation_fragment": ("citecheck.recommendation_fragment", rec_recommendation_fragment),
    "citecheck-diagnostic_fragment": ("citecheck.diagnostic_fragment", rec_diagnostic_fragment),
    "citecheck-constants": ("citecheck.constants", rec_cite_constants),
    "citecheck-split_draft_sentences": ("citecheck.split_draft_sentences", rec_split_draft_sentences),
    "citecheck-make_sentence_id": ("citecheck.make_sentence_id", rec_make_sentence_id),
    "citecheck-is_summary_section": ("citecheck.is_summary_section", rec_is_summary_section),
    "citecheck-is_clinician_authored_section_id": (
        "citecheck.is_clinician_authored_section_id",
        rec_is_clinician_authored_section_id,
    ),
    "citecheck-evidence_map": ("citecheck.evidence_map (fixture evidence)", rec_evidence_map),
    "citecheck-cite_check_from_text": ("citecheck.cite_check", rec_cite_check_from_text),
    "citecheck-cite_check_fixture_drafts": ("citecheck.cite_check", rec_cite_check_fixture_drafts),
    "citecheck-cite_check_existing": ("citecheck.cite_check", rec_cite_check_existing),
    "citecheck-cite_check_provided": ("citecheck.cite_check", rec_cite_check_provided),
    "citecheck-cite_check_provided_errors": ("citecheck.cite_check", rec_cite_check_provided_errors),
    "citecheck-draft_sentence_ordinal": ("citecheck.DraftSentence", rec_draft_sentence_ordinal),
    "extract-extract_evidence": ("extract.extract_evidence", rec_extract_evidence),
    "extract-extract_candidates": ("extract.extract_candidates", rec_extract_candidates),
    "extract-extract_candidates_blank_provider": (
        "extract.extract_candidates",
        rec_extract_candidates_blank_provider,
    ),
    "extract-evidence_id": ("evidence.evidence_id", rec_evidence_id),
    "categorize-suggest_category_and_role": (
        "categorize.suggest_category+suggest_role",
        rec_suggest_category_and_role,
    ),
    "categorize-tables": ("categorize.tables", rec_categorize_tables),
    "extract-verify_quote_and_span_text": ("spans.verify_quote+span_text", rec_verify_quote_and_span_text),
    "extract-span_validation": ("spans.Span", rec_span_validation),
    "extract-material_provider_rule": ("material.Material", rec_material_provider_rule),
    "protected-is_protected": ("protected.is_protected", rec_is_protected),
    "protected-find_protected": ("protected.find_protected", rec_find_protected),
    "protected-filter_protected_passages": (
        "protected.filter_protected_passages",
        rec_filter_protected_passages,
    ),
    "protected-vocabulary": ("protected.vocabulary", rec_protected_vocabulary),
    "protected-zero_width_allowlist": ("protected.is_protected", rec_protected_zero_width_allowlist),
    "redact-redact_text": ("redact.redact_text", rec_redact_text),
    "redact-find_identifiers": ("redact.find_identifiers", rec_find_identifiers),
    "redact-gate_pii": ("redact.gate_pii", rec_gate_pii),
    "redact-restore_text": ("redact.restore_text", rec_restore_text),
    "redact-redact_parts": ("redact.redact_parts", rec_redact_parts),
    "redact-tables": ("redact.tables", rec_redact_tables),
    "redact-mask_for_egress": ("redact.mask_for_egress", rec_mask_for_egress),
    "redact-output_categories": ("redact.output_categories", rec_output_categories),
    "templates-load_template_real": ("report_templates.load_template", rec_load_template_real),
    "templates-list_templates": ("report_templates.list_templates", rec_list_templates),
    "templates-load_template_unknown": ("report_templates.load_template", rec_load_template_unknown),
    "templates-manifest_mutations": ("report_templates.load_template", rec_manifest_mutations),
    "templates-manifest_error_messages": ("report_templates.load_template", rec_manifest_error_messages),
    "templates-missing_companion_file": ("report_templates.load_template", rec_missing_companion_file),
    "templates-invalid_manifest_json": ("report_templates.load_template", rec_invalid_manifest_json),
}


def main() -> int:
    counts: dict[str, int] = {}
    for name, (function, record) in RECORDERS.items():
        cases = record()
        fx.dump_fixture(fx.ORACLE_DIR / f"{name}.json", function, cases)
        counts[name] = len(cases)
    area_totals: dict[str, int] = {}
    for name, count in counts.items():
        sys.stdout.write(f"{count:6d}  {name}\n")
        area = name.split("-", 1)[0]
        area_totals[area] = area_totals.get(area, 0) + count
    for area, total in sorted(area_totals.items()):
        sys.stdout.write(f"{total:6d}  AREA {area}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
