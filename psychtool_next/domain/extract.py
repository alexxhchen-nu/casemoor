"""Rule-based evidence extraction (Requirement 10.2; legacy ADR 0014).

Evidence is for the clinician's review, not a conclusion. The only extractor is
:class:`RuleExtractor` (local rules, no model calls). Every candidate is checked
verbatim against its source span by :func:`extract_evidence`, which drops, never
repairs, a candidate whose quote is not exactly ``passage.text[start:end]``.
Candidates are never merged or de-duplicated (R4-AC3).

Performance rule (CODING_STANDARDS.md): extraction stays linear. The sentence
splitter inspects at most a few characters before each ``.`` and never copies a
prefix of the text; ``tests/next/test_domain_extract_differential.py`` carries
the perf guard.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Protocol

from psychtool_next.domain.categorize import default_rules, suggest_category, suggest_role
from psychtool_next.domain.evidence import evidence_id
from psychtool_next.domain.material import Material, Passage
from psychtool_next.domain.spans import Span, verify_quote_in

EXTRACTOR_NAME: Final = "rule"

# "!", "?", the CJK full stop and the full-width "!" and "?" (escaped) always end a
# sentence; a "." does not end one before a non-whitespace character ("a.m", "1.5")
# nor after a known abbreviation.
_STRONG_TERMINATORS: Final = "!?\u3002\uff01\uff1f"
_TERMINATORS: Final = "." + _STRONG_TERMINATORS
_KNOWN_ABBREVIATIONS: Final = frozenset(
    {"a.m", "p.m", "mr", "mrs", "ms", "dr", "e.g", "i.e", "etc", "vs", "approx"}
)
_MAX_WORD_LOOKBACK: Final = 10


def _is_sentence_end(text: str, dot_index: int) -> bool:
    """True when the "." at ``dot_index`` really ends a sentence.

    Looks back at most ``_MAX_WORD_LOOKBACK`` characters, so each "." costs O(1).
    """
    if dot_index + 1 < len(text) and not text[dot_index + 1].isspace():
        return False
    index = dot_index
    while index > 0 and text[index - 1].isspace():
        index -= 1
    chars: list[str] = []
    while index > 0 and len(chars) < _MAX_WORD_LOOKBACK:
        char = text[index - 1]
        if char.isalnum() or char == ".":
            chars.append(char)
            index -= 1
        else:
            break
    word = "".join(reversed(chars)).lower().strip(".")
    return word not in _KNOWN_ABBREVIATIONS


def _sentence_chunks(text: str) -> list[str]:
    """Chunks split at real sentence ends, each terminator included."""
    chunks: list[str] = []
    start = 0
    for index, char in enumerate(text):
        if char == ".":
            if not _is_sentence_end(text, index):
                continue
        elif char not in _STRONG_TERMINATORS:
            continue
        chunks.append(text[start : index + 1])
        start = index + 1
    if start < len(text):
        chunks.append(text[start:])
    return chunks


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in text)


def _min_length(text: str) -> int:
    # CJK carries more per character: shorter Chinese quotes stay checkable.
    return 4 if _has_cjk(text) else 6


@dataclass(frozen=True, slots=True)
class EvidenceCandidate:
    """One checkable sentence from one passage, with its verbatim span."""

    id: str
    quote: str
    span: Span
    paragraph: int  # 1-based passage position in the material

    def __post_init__(self) -> None:
        if self.paragraph < 1:
            raise ValueError("paragraph must be at least 1")


class Extractor(Protocol):
    """The extractor seam: turns one material into candidates."""

    name: str

    def extract(self, material: Material) -> list[EvidenceCandidate]: ...


class RuleExtractor:
    """Per passage, split into sentences and keep the long enough ones.

    For each sentence: trim whitespace, strip one trailing terminator, skip a
    quote shorter than 6 characters (4 when it contains CJK), and locate it by
    searching forward from the previous sentence's end so repeated sentences get
    distinct spans. Ids are ``{material.id}-v{version}-{passage.id}-s{n}`` with
    ``n`` the 1-based kept-sentence index inside the passage.
    """

    name = EXTRACTOR_NAME

    def extract(self, material: Material) -> list[EvidenceCandidate]:
        candidates: list[EvidenceCandidate] = []
        for paragraph, passage in enumerate(material.passages, start=1):
            sentence_number = 0
            search_from = 0
            for chunk in _sentence_chunks(passage.text):
                sentence = chunk.strip()
                if sentence and sentence[-1] in _TERMINATORS:
                    sentence = sentence[:-1].rstrip()
                if len(sentence) < _min_length(sentence):
                    continue
                relative = passage.text.find(sentence, search_from)
                if relative < 0:
                    relative = passage.text.find(sentence)
                if relative < 0:
                    continue
                sentence_number += 1
                end = relative + len(sentence)
                search_from = end
                candidates.append(
                    EvidenceCandidate(
                        id=f"{material.id}-v{material.version}-{passage.id}-s{sentence_number}",
                        quote=sentence,
                        span=Span(
                            material_id=material.id,
                            material_version=material.version,
                            passage_id=passage.id,
                            start=relative,
                            end=end,
                        ),
                        paragraph=paragraph,
                    )
                )
        return candidates


@dataclass(frozen=True, slots=True)
class EvidenceResult:
    """Verified evidence items plus the count of dropped candidates."""

    items: tuple[EvidenceCandidate, ...]
    dropped: int


def extract_evidence(extractor: Extractor, materials: Sequence[Material]) -> EvidenceResult:
    """Run one extractor and keep only candidates whose quote matches its span."""
    items: list[EvidenceCandidate] = []
    dropped = 0
    for material in materials:
        passages_by_id = {passage.id: passage.text for passage in material.passages}
        for candidate in extractor.extract(material):
            if verify_quote_in(passages_by_id, material, candidate.span, candidate.quote):
                items.append(candidate)
            else:
                dropped += 1
    return EvidenceResult(items=tuple(items), dropped=dropped)


# --- candidates with suggestions (same signature as the legacy bridge) -----------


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
        passages=tuple(Passage(id=pid, text=text) for pid, text in passages),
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
                id=evidence_id(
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
    return out, result.dropped
