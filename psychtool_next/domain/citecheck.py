"""Citation check and the draft wording guard (Requirement 10.3; legacy ADR 0021).

Pure and read-only. A draft is a list of sentences; each sentence either cites
active evidence (it shares a verbatim slice with an evidence quote) or does not.
The state of every sentence is recomputed here, never taken from the caller.

The wording guard has one outcome: refuse. A blocked draft returns a fixed reason
and the caller's text is left exactly as written. Nothing in this module strips,
replaces or repairs wording, and the verdict carries no rewritten text at all
(ADR 0021).

Decisions are the ones recorded from the removed legacy ``citecheck`` module; the
differential test compares them with ``tests/fixtures/oracle``. The TypeScript copy
in the removed ``web/`` front end and its consistency test were deleted in
casemoor-rename task 3.3; ``web2`` has no wording guard of its own.
The recommendation list is pending psychologist validation (待验证); the ordinary
phrases it still blocks ("the results suggest", "should be noted", "advisory",
"suggestion") are intentionally not relaxed here.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from psychtool_next.domain.extract import _TERMINATORS, _min_length, _sentence_chunks
from psychtool_next.domain.section import CLINICIAN_AUTHORED_KEYS

SentenceState = Literal["needs_review", "verified", "unverified", "my_judgment"]
VALID_SENTENCE_STATES: Final[frozenset[str]] = frozenset(
    {"needs_review", "verified", "unverified", "my_judgment"}
)

SUMMARY_DRAFT_REASON: Final = (
    "a Summary draft must not contain diagnostic or recommendation wording"
)
DRAFT_FILTER_REASON: Final = (
    "draft text must not contain diagnostic wording or un-uploaded manual text"
)

# The fixed disclaimer the dimension view shows is never a draft violation.
DISCLAIMER_PHRASE: Final = "this is not a diagnosis"

# Diagnostic phrases (legacy dimensions.DIAGNOSIS_PHRASES minus the disclaimer).
DRAFT_DIAGNOSIS_PHRASES: Final[tuple[str, ...]] = (
    "meets criteria",
    "consistent with a diagnosis of",
    "diagnosis is",
    "suggests a diagnosis",
    "diagnosed with",
    "criteria for",
)

# Manual-style fragments: allowed only as a verbatim substring of uploaded text.
CRITERION_PATTERNS: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(r"\bcriteri(?:a|on)\s+[A-Za-z]{0,2}\.?\s*\d+\b", re.IGNORECASE),
    re.compile(r"\b[A-TV-Z]\d{2}\.\d{1,4}\b"),
    re.compile(r"\b\d{3}\.\d{2,4}\b"),
    re.compile(r"\b[A-Z]\.\d{1,2}\b"),
    re.compile(r"\bdsm\b", re.IGNORECASE),
    re.compile(r"\bicd\b", re.IGNORECASE),
)

# Recommendation wording, Summary only. Literal and case-insensitive, deliberately
# not a semantic detector. "refer" is not a bare stem (PT-23): it only counts as
# referral phrasing, so "for reference", "the reference group" and "referred by
# her school" pass.
RECOMMENDATION_STEMS: Final[tuple[str, ...]] = ("recommend", "advis", "suggest")
RECOMMENDATION_SHOULD_PATTERNS: Final[tuple[str, ...]] = (
    "should be",
    "should receive",
    "should undergo",
    "should consider",
)
RECOMMENDATION_PHRASES: Final[tuple[str, ...]] = ("treatment plan",)

_STEM_RE: Final = re.compile(
    r"\b(?:" + "|".join(re.escape(stem) for stem in RECOMMENDATION_STEMS) + r")\w*",
    re.IGNORECASE,
)
_SHOULD_RE: Final = re.compile(r"\bshould\s+(?:be|receive|undergo|consider)\b", re.IGNORECASE)
# "refer to", "refer her/him/them to", "refer ... to/for" (at most three words in
# between, e.g. "refer the family to"), "referral to/for", "should be referred",
# "referred to/for".
REFERRAL_PATTERN: Final = (
    r"\b(?:"
    r"refer(?:\s+\w+){0,3}\s+(?:to|for)"
    r"|referral\s+(?:to|for)"
    r"|should\s+be\s+referred"
    r"|referred\s+(?:to|for)"
    r")\b"
)
_REFERRAL_RE: Final = re.compile(REFERRAL_PATTERN, re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class CiteSentence:
    """One sentence of a draft with the evidence it cites and its state."""

    sentence_id: str
    ordinal: int
    text: str
    evidence_ids: tuple[str, ...]
    state: str

    def __post_init__(self) -> None:
        if self.ordinal < 1:
            raise ValueError("ordinal must be at least 1")


@dataclass(frozen=True, slots=True)
class CiteVerdict:
    """The read-only outcome of checking one draft.

    There is deliberately no text field: a blocked draft is refused, and the
    caller keeps its own text unchanged.
    """

    sentences: tuple[CiteSentence, ...]
    blocked: bool
    detail: str | None


def make_sentence_id(section_id: str, ordinal: int, text: str) -> str:
    """``sent_`` + first 24 hex of sha256 over section id, ordinal and text."""
    payload = section_id + "\x1f" + str(ordinal) + "\x1f" + text
    return "sent_" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def split_draft_sentences(text: str) -> list[str]:
    """Split a draft into stripped, non-empty sentences (the extractor's splitter)."""
    chunks = [chunk.strip() for chunk in _sentence_chunks(text)]
    return [chunk for chunk in chunks if chunk]


def is_summary_section(section_id: str, title: str | None = None) -> bool:
    """True for the Summary section, by id or by title (case-insensitive)."""
    if section_id == "summary":
        return True
    return bool(title) and (title or "").strip().casefold() == "summary"


def is_clinician_authored_section_id(section_id: str) -> bool:
    return section_id in CLINICIAN_AUTHORED_KEYS


# --- sentence records ----------------------------------------------------------


def _normalize_for_match(text: str) -> str:
    """Casefold, collapse whitespace, strip one trailing sentence terminator."""
    collapsed = re.sub(r"\s+", " ", text).strip()
    if collapsed and collapsed[-1] in _TERMINATORS:
        collapsed = collapsed[:-1].rstrip()
    return collapsed.casefold()


def _quotes_overlap(sentence: str, quote: str) -> bool:
    """True when one normalized side contains the other with enough length."""
    left = _normalize_for_match(sentence)
    right = _normalize_for_match(quote)
    if not left or not right:
        return False
    if right in left:
        fragment = right
    elif left in right:
        fragment = left
    else:
        return False
    return len(fragment) >= _min_length(fragment)


def _dedupe(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))


def _find_existing(
    existing: Sequence[CiteSentence], sentence_id: str, ordinal: int, text: str
) -> CiteSentence | None:
    for sentence in existing:
        if sentence.sentence_id == sentence_id:
            return sentence
    for sentence in existing:
        if sentence.ordinal == ordinal and sentence.text == text:
            return sentence
    return None


def _compute_state(
    existing: Sequence[CiteSentence],
    sentence_id: str,
    ordinal: int,
    text: str,
    evidence_ids: tuple[str, ...],
    caller_state: str,
) -> SentenceState:
    """Recompute one sentence's state; the caller's state is never trusted.

    ``my_judgment`` (existing or supplied) is always kept. A sourced sentence is
    ``needs_review``, or ``verified`` only when the matching existing sentence was
    verified and its evidence ids are still a subset. An unsourced sentence that is
    not ``my_judgment`` is ``unverified``.
    """
    found = _find_existing(existing, sentence_id, ordinal, text)
    existing_state = found.state if found else None
    existing_evidence = found.evidence_ids if found else ()
    if existing_state == "my_judgment" or caller_state == "my_judgment":
        return "my_judgment"
    if evidence_ids:
        if existing_state == "verified" and set(existing_evidence) <= set(evidence_ids):
            return "verified"
        return "needs_review"
    return "unverified"


def _build_from_text(
    section_id: str,
    text: str,
    evidence: Mapping[str, str],
    existing: Sequence[CiteSentence],
) -> tuple[CiteSentence, ...]:
    built: list[CiteSentence] = []
    for ordinal, chunk in enumerate(split_draft_sentences(text), start=1):
        sentence_id = make_sentence_id(section_id, ordinal, chunk)
        matched = _dedupe(eid for eid, quote in evidence.items() if _quotes_overlap(chunk, quote))
        state = _compute_state(existing, sentence_id, ordinal, chunk, matched, "needs_review")
        built.append(CiteSentence(sentence_id, ordinal, chunk, matched, state))
    return tuple(built)


def _canonicalize(
    section_id: str,
    provided: Sequence[CiteSentence],
    known_evidence_ids: frozenset[str],
    existing: Sequence[CiteSentence],
) -> tuple[CiteSentence, ...]:
    """Recompute ids and ordinals, validate cited ids, recompute states (strict)."""
    built: list[CiteSentence] = []
    for ordinal, supplied in enumerate(provided, start=1):
        chunk = (supplied.text or "").strip()
        if not chunk:
            raise ValueError("sentence text must not be empty")
        sentence_id = make_sentence_id(section_id, ordinal, chunk)
        ordered = _dedupe(supplied.evidence_ids)
        missing = [eid for eid in ordered if eid not in known_evidence_ids]
        if missing:
            raise ValueError(f"unknown evidence id for this case: {missing[0]!r}")
        state = _compute_state(existing, sentence_id, ordinal, chunk, ordered, supplied.state)
        built.append(CiteSentence(sentence_id, ordinal, chunk, ordered, state))
    return tuple(built)


# --- wording guard ---------------------------------------------------------------


def diagnostic_fragment(text: str, uploaded_texts: Sequence[str]) -> str | None:
    """First disallowed diagnostic or manual fragment, or None when clean.

    Diagnostic phrases are always refused. A criterion/DSM/ICD fragment is refused
    unless it is an exact substring of an uploaded text (R7-AC8).
    """
    lowered = text.casefold()
    for phrase in DRAFT_DIAGNOSIS_PHRASES:
        index = lowered.find(phrase)
        if index >= 0:
            return text[index : index + len(phrase)]
    for pattern in CRITERION_PATTERNS:
        match = pattern.search(text)
        if match is not None:
            fragment = match.group(0)
            if not any(fragment in uploaded for uploaded in uploaded_texts):
                return fragment
    return None


def recommendation_fragment(text: str) -> str | None:
    """First recommendation wording in ``text``, or None. Summary guard only."""
    match = _STEM_RE.search(text)
    if match is not None:
        return match.group(0)
    lowered = text.casefold()
    for phrase in RECOMMENDATION_PHRASES:
        index = lowered.find(phrase)
        if index >= 0:
            return text[index : index + len(phrase)]
    match = _REFERRAL_RE.search(text)
    if match is not None:
        return match.group(0)
    match = _SHOULD_RE.search(text)
    if match is not None:
        return match.group(0)
    return None


def check_draft_text(
    section_id: str,
    text: str,
    uploaded_texts: Sequence[str] = (),
    *,
    clinician_authored: bool = False,
    title: str | None = None,
) -> str | None:
    """The fixed refusal reason for a draft, or None when it may be saved.

    Refuse only. The text is never altered, and a clinician-authored section is
    never filtered.
    """
    if clinician_authored:
        return None
    diagnostic = diagnostic_fragment(text, uploaded_texts)
    if is_summary_section(section_id, title):
        if diagnostic is not None or recommendation_fragment(text) is not None:
            return SUMMARY_DRAFT_REASON
        return None
    if diagnostic is not None:
        return DRAFT_FILTER_REASON
    return None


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
    """Annotate a draft against active evidence and apply the wording guard.

    ``evidence`` maps evidence id to quote (matching uses only these).
    ``known_evidence_ids`` is every persisted id, checked when ``provided``
    sentences are canonicalized; an unknown id raises ``ValueError``. Writes
    nothing and never rewrites ``text``.
    """
    if provided is None:
        built = _build_from_text(section_id, text, evidence, existing)
    else:
        built = _canonicalize(section_id, provided, frozenset(known_evidence_ids), existing)
    reason = check_draft_text(
        section_id,
        text,
        uploaded_texts,
        clinician_authored=clinician_authored,
        title=title,
    )
    return CiteVerdict(sentences=built, blocked=reason is not None, detail=reason)


__all__ = [
    "CRITERION_PATTERNS",
    "DISCLAIMER_PHRASE",
    "DRAFT_DIAGNOSIS_PHRASES",
    "DRAFT_FILTER_REASON",
    "RECOMMENDATION_PHRASES",
    "RECOMMENDATION_SHOULD_PATTERNS",
    "RECOMMENDATION_STEMS",
    "REFERRAL_PATTERN",
    "SUMMARY_DRAFT_REASON",
    "VALID_SENTENCE_STATES",
    "CiteSentence",
    "CiteVerdict",
    "SentenceState",
    "check_draft_text",
    "cite_check",
    "diagnostic_fragment",
    "is_clinician_authored_section_id",
    "is_summary_section",
    "make_sentence_id",
    "recommendation_fragment",
    "split_draft_sentences",
]
