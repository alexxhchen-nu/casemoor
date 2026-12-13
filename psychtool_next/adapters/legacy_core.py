"""Temporary bridge to the pure functions of the Legacy_System core.

The New_System has not re-implemented identifier masking, the protected-content
screen, rule-based evidence extraction, categorization, the citation check or
the report template manifest. Until it does, this module wraps those legacy
functions behind typed, narrow functions so nothing else in ``psychtool_next``
imports ``psychtool`` directly.

Only functions that take plain values are wrapped. None of them touches the
legacy store, a network or a file other than the template manifests. This
module is removed at cutover (task 10.1) once each wrapped function has a
native replacement; it is listed as an open item in WORKLOG.md.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from psychtool.core.categorize import (
    CATEGORY_KEYS as _CATEGORY_KEYS,
)
from psychtool.core.categorize import (
    ROLE_KEYS as _ROLE_KEYS,
)
from psychtool.core.categorize import (
    RULES_VERSION as _RULES_VERSION,
)
from psychtool.core.categorize import default_rules, suggest_category, suggest_role
from psychtool.core.citecheck import (
    DraftFilterBlockedError,
    DraftSentence,
    SentenceEvidence,
    citecheck_text,
)
from psychtool.core.evidence_store import evidence_id as _evidence_id
from psychtool.core.extract import RuleExtractor, extract_evidence
from psychtool.core.protected import find_protected, is_protected
from psychtool.core.redact import find_identifiers, gate_pii, redact_parts, redact_text
from psychtool.core.report_templates import (
    is_clinician_authored_section,
    load_template,
    manifest_as_dict,
)
from psychtool.core.workspace import Material, Passage

from psychtool_next.application.ingest_upload import IdentifierFinding, IdentifierOutcome

CATEGORY_KEYS: frozenset[str] = frozenset(_CATEGORY_KEYS)
ROLE_KEYS: frozenset[str] = frozenset(_ROLE_KEYS)
RULES_VERSION: str = _RULES_VERSION
EXTRACTOR_NAME = "rule"
CLINICIAN_CATEGORY_REASON = "You chose this category."
CLINICIAN_ROLE_REASON = "You chose this source role."

__all__ = [
    "CATEGORY_KEYS",
    "CLINICIAN_CATEGORY_REASON",
    "CLINICIAN_ROLE_REASON",
    "EXTRACTOR_NAME",
    "ROLE_KEYS",
    "RULES_VERSION",
    "CandidateEvidence",
    "CiteSentence",
    "CiteVerdict",
    "LocalIdentifierProcessor",
    "ProtectedContentScreen",
    "TemplateNotFound",
    "TemplateSection",
    "TemplateView",
    "cite_check",
    "evidence_labels",
    "extract_candidates",
    "is_protected_text",
    "load_template_view",
    "mask_for_egress",
    "output_categories",
    "template_manifests",
]


class ProtectedContentScreen:
    """``ContentScreen`` over the legacy protected-content matcher."""

    def blocked_indexes(self, texts: Sequence[str]) -> Sequence[int]:
        return list(find_protected(list(texts)))


def is_protected_text(text: str) -> bool:
    return bool(is_protected(text))


class LocalIdentifierProcessor:
    """``IdentifierProcessor`` over the legacy masking rules. Local, no model access.

    The first ``metadata_parts`` texts are metadata (title, provider, date). They
    are masked, but findings are reported over the remaining passage texts only,
    as the legacy upload did.
    """

    def __init__(self, known_names: Sequence[str] = (), *, metadata_parts: int = 3) -> None:
        self._names = tuple(known_names)
        self._metadata_parts = metadata_parts

    def process(self, texts: Sequence[str]) -> IdentifierOutcome:
        redacted, token_map = redact_parts(list(texts), known_names=self._names)
        body = "\n\n".join(texts[self._metadata_parts :])
        findings = tuple(
            IdentifierFinding(category=str(hit["category"]), label=str(hit["label"]))
            for hit in find_identifiers(body, known_names=self._names)
        )
        return IdentifierOutcome(
            redacted=tuple(redacted), token_map=dict(token_map), findings=findings
        )


def mask_for_egress(
    text: str, known_names: Sequence[str]
) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    """Mask ``text`` for a model request.

    Returns ``(masked, categories_masked, residual_categories)``. Residual
    categories are identifier kinds still found in the masked text; a non-empty
    result means the request must not be prepared.
    """
    masked, token_map = redact_text(text, known_names=tuple(known_names))
    categories: set[str] = set()
    for token in token_map:
        if token.startswith("[[") and token.endswith("]]"):
            body = token[2:-2].rsplit("_", 1)[0]
            categories.add(body.lower())
    residual = tuple(sorted({str(f["category"]) for f in find_identifiers(masked)}))
    return masked, tuple(sorted(categories)), residual


def output_categories(text: str, known_names: Sequence[str]) -> list[str]:
    """Identifier categories found in model output (empty means clean)."""
    return sorted({str(f["category"]) for f in gate_pii(text, known_names=tuple(known_names))})


# --- evidence ------------------------------------------------------------------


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
    """Rule-based evidence candidates for one material version.

    ``passages`` is ``(passage_id, text)`` of the stored (original) text.
    Returns the verified candidates and the number dropped by the span check.
    """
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
    """Display labels for category and role keys, including fallback keys."""
    rules = default_rules()
    categories = {rule.key: rule.label for rule in rules.categories}
    categories["uncategorized"] = "Uncategorized"
    categories["other"] = "Other"
    roles = {rule.key: rule.label for rule in rules.roles}
    roles["to_confirm"] = "To confirm"
    return categories, roles


# --- templates -----------------------------------------------------------------


class TemplateNotFound(LookupError):
    """No template with this id."""


@dataclass(frozen=True, slots=True)
class TemplateSection:
    id: str
    title: str
    required: bool
    review_gate: str
    clinician_authored: bool


@dataclass(frozen=True, slots=True)
class TemplateView:
    template_id: str
    version: int
    sections: tuple[TemplateSection, ...]


def load_template_view(template_id: str) -> TemplateView:
    try:
        template = load_template(template_id)
    except (KeyError, FileNotFoundError, ValueError, OSError):
        raise TemplateNotFound("template not found") from None
    return TemplateView(
        template_id=template.template_id,
        version=template.version,
        sections=tuple(
            TemplateSection(
                id=s.id,
                title=s.title,
                required=s.required,
                review_gate=s.review_gate,
                clinician_authored=bool(is_clinician_authored_section(s)),
            )
            for s in template.sections
        ),
    )


def template_manifests() -> list[dict[str, object]]:
    from psychtool.core.report_templates import list_templates

    return [dict(manifest_as_dict(t)) for t in list_templates()]


# --- citation check --------------------------------------------------------------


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
    """Annotate a draft against active evidence. Writes nothing."""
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


def _to_draft(sentence: CiteSentence) -> DraftSentence:
    return DraftSentence(
        sentence_id=sentence.sentence_id,
        ordinal=sentence.ordinal,
        text=sentence.text,
        evidence_ids=list(sentence.evidence_ids),
        state=sentence.state,
    )


class DraftBlocked(DraftFilterBlockedError):
    """Re-export so callers need not import ``psychtool``."""
