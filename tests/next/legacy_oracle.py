"""Legacy oracle for the differential tests (task 6.13, Requirements 10.1, 10.3).

Thin wrappers over the pure functions of the legacy ``psychtool`` package. They exist
only so the differential tests can compare the rebuilt ``psychtool_next.domain``
modules against the legacy behaviour. Nothing under ``psychtool_next`` imports this
module or the legacy package. ``tests/`` is outside the ruff and mypy scope.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from psychtool.core.categorize import default_rules, suggest_category, suggest_role
from psychtool.core.citecheck import DraftSentence, SentenceEvidence, citecheck_text
from psychtool.core.evidence_store import evidence_id as _evidence_id
from psychtool.core.extract import RuleExtractor, extract_evidence
from psychtool.core.redact import find_identifiers, gate_pii, redact_text
from psychtool.core.workspace import Material, Passage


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
                id=_evidence_id(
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
class CiteSentence:
    sentence_id: str
    ordinal: int
    text: str
    evidence_ids: tuple[str, ...]
    state: str


@dataclass(frozen=True, slots=True)
class CiteVerdict:
    sentences: tuple[CiteSentence, ...]
    blocked: bool
    detail: str | None


def _to_draft(sentence: CiteSentence) -> DraftSentence:
    return DraftSentence(
        sentence_id=sentence.sentence_id,
        ordinal=sentence.ordinal,
        text=sentence.text,
        evidence_ids=list(sentence.evidence_ids),
        state=sentence.state,
    )


def cite_check(
    *,
    section_id: str,
    title: str,
    text: str,
    clinician_authored: bool,
    evidence: Mapping[str, str],
    known_evidence_ids: Sequence[str],
    existing: Sequence[CiteSentence],
    uploaded_texts: Sequence[str],
    provided: Sequence[CiteSentence] | None,
) -> CiteVerdict:
    result = citecheck_text(
        section_id=section_id,
        text=text,
        evidence=[SentenceEvidence(evidence_id=k, quote=v) for k, v in evidence.items()],
        existing_sentences=[_to_draft(s) for s in existing],
        uploaded_texts=list(uploaded_texts),
        sentences=None if provided is None else [_to_draft(s) for s in provided],
        clinician_authored=clinician_authored,
        title=title,
        strict_evidence=provided is not None,
        known_evidence_ids=list(known_evidence_ids),
    )
    return CiteVerdict(
        sentences=tuple(
            CiteSentence(s.sentence_id, s.ordinal, s.text, tuple(s.evidence_ids), s.state)
            for s in result.sentences
        ),
        blocked=bool(result.blocked),
        detail=result.detail,
    )
