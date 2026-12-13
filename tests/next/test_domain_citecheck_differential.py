"""Differential tests: ``psychtool_next.domain.citecheck`` against legacy citecheck.

Task 6.12, Requirements 10.3, 10.5. Legacy is imported inside the tests only. There
is no allowlist: the two implementations must decide identically on every input,
including the ordinary phrases ADR 0021 documents as still blocked (待验证). Those
are asserted as blocked here on purpose; do not relax them without the psychologist.
"""

from __future__ import annotations

import pytest
from psychtool_next.domain import citecheck as new
from psychtool_next.domain.citecheck import CiteSentence
from tests.next.domain_corpus import fixture_materials, fixture_texts

# --- curated inputs -------------------------------------------------------------

# ADR 0021: blocked referral stems (PT-23), one per accepted phrasing.
BLOCKED_REFERRAL = (
    "The team will refer to a community tutor.",
    "I will refer her to a community tutor.",
    "I will refer him to a community tutor.",
    "I will refer them to a community tutor.",
    "The team will refer the family to a community tutor.",
    "The team will refer for a community tutor evaluation.",
    "A referral to a community tutor is already in the file.",
    "A referral for a community tutor is already in the file.",
    "The student should be referred to a community tutor.",
    "The student was referred to a community tutor.",
    "The student was referred for a hearing screen.",
    "REFER HER TO the tutor",
    "refer one two three to the tutor",
    "refer one two three four to the tutor",  # four words in between: not caught
)
# ADR 0021: false-positive phrases PT-23 lets through.
ALLOWED_REFERENCE = (
    "For reference, the session started at 9.",
    "The reference group scored in the mid range.",
    "She was referred by her school for this evaluation.",
    "A referee was present.",
    "Referencing the manual is not needed.",
    "Prefer to sit near the door.",
    "He prefers to read.",
)
# ADR 0021: still blocked and still 待验证. Tested as blocked, never relaxed.
STILL_BLOCKED_PENDING = (
    "The results suggest a slower processing speed on this task.",
    "It should be noted that the session ran past the scheduled time.",
    "The advisory committee met last week.",
    "A suggestion in the file is to repeat the timed task.",
)
RECOMMENDATION_SAMPLES = (
    "A treatment plan is already on file from last year.",
    "The TREATMENT PLAN was filed.",
    "I recommend weekly sessions with the school counselor.",
    "The notes advised a follow-up meeting next month.",
    "The student should be offered a quieter testing room.",
    "The student should receive extra time on written tasks.",
    "The student should undergo a hearing screen before the next visit.",
    "The team should consider a later start time for testing.",
    "should\nbe done",
    "she shouldn't be here",
    "Recommendation letters are on file.",
    "unrecommended",
)
# Legacy tests/test_citecheck.py inputs.
LEGACY_TEST_TEXTS = (
    "The teacher notes that the client often looks out the window after ten minutes.",
    "The client is one of the most outgoing students in the class.",
    "The teacher notes that the client often looks out the window after ten minutes. "
    "The client is one of the most outgoing students in the class.",
    "The results suggests a diagnosis of a learning difficulty.",
    "The scores are below the mid range. This is not a diagnosis, only a summary of testing.",
    "This presentation is consistent with a diagnosis of inattention.",
    "The notes mention Criterion A1 in passing.",
    "FAKE OFFLINE RESPONSE \u2014 synthetic placeholder only.\n\nSecond paragraph stays intact.",
    "My impression is consistent with a diagnosis of a reading difficulty.",
    "I recommend a change of school.",
    "I recommend weekly tutoring.",
)
DIAGNOSTIC_SAMPLES = (
    "She meets criteria for the label.",
    "The diagnosis is clear.",
    "He was diagnosed with something.",
    "Criteria for the task were met.",
    "This suggests a diagnosis of delay.",
    "THIS IS NOT A DIAGNOSIS.",
    "Code F90.0 was listed.",
    "Code 314.01 was listed.",
    "Item A.1 was listed.",
    "The DSM was mentioned. The ICD too.",
    "dsm",
    "icdx",
    "criterion 1 and criteria A.1",
    "Scores sit below the mid range on working memory.",
)
EDGE_SAMPLES = ("", "   ", "\n", ".", "!!!", "好的。可以。", "他建议每周辅导。", "x" * 5000)

CURATED = (
    BLOCKED_REFERRAL
    + ALLOWED_REFERENCE
    + STILL_BLOCKED_PENDING
    + RECOMMENDATION_SAMPLES
    + LEGACY_TEST_TEXTS
    + DIAGNOSTIC_SAMPLES
    + EDGE_SAMPLES
)
ALL_TEXTS = CURATED + tuple(fixture_texts())

UPLOADED_VARIANTS: tuple[tuple[str, ...], ...] = (
    (),
    ("The teacher's list includes Criterion A1 as a heading.",),
    ("Code F90.0 appears in the upload", "DSM", "Item A.1"),
)

SECTIONS = (
    ("summary", None, False),
    ("summary", "Summary", True),
    ("other", "  SUMMARY ", False),
    ("other", "summary", True),
    ("history", None, False),
    ("history", "History", False),
    ("clinical_impressions", None, True),
    ("recommendations", None, True),
    ("findings", "Findings", False),
)


def _legacy_check(
    section_id: str, text: str, uploaded: tuple[str, ...], clinician: bool, title: str | None
) -> str | None:
    from psychtool.core.citecheck import check_draft_text

    return check_draft_text(section_id, text, uploaded, clinician_authored=clinician, title=title)


# --- tests ----------------------------------------------------------------------


def test_corpus_covers_every_adr_phrase_and_fixtures() -> None:
    assert len(BLOCKED_REFERRAL) >= 11
    assert len(STILL_BLOCKED_PENDING) == 4
    assert len(ALL_TEXTS) > len(CURATED) + 20


@pytest.mark.parametrize("uploaded", UPLOADED_VARIANTS)
@pytest.mark.parametrize(("section_id", "title", "clinician"), SECTIONS)
def test_check_draft_text_matches_legacy(
    section_id: str, title: str | None, clinician: bool, uploaded: tuple[str, ...]
) -> None:
    for text in ALL_TEXTS:
        got = new.check_draft_text(
            section_id, text, uploaded, clinician_authored=clinician, title=title
        )
        assert got == _legacy_check(section_id, text, uploaded, clinician, title), text


def test_recommendation_and_diagnostic_fragments_match_legacy() -> None:
    from psychtool.core.citecheck import _diagnostic_fragment, _recommendation_fragment

    for text in ALL_TEXTS:
        assert new.recommendation_fragment(text) == _recommendation_fragment(text), text
        for uploaded in UPLOADED_VARIANTS:
            assert new.diagnostic_fragment(text, uploaded) == _diagnostic_fragment(
                text, uploaded
            ), text


def test_lists_and_reasons_match_legacy() -> None:
    from psychtool.core import citecheck as old
    from psychtool.core import dimensions as old_dim

    assert new.RECOMMENDATION_STEMS == old.RECOMMENDATION_STEMS
    assert new.RECOMMENDATION_SHOULD_PATTERNS == old.RECOMMENDATION_SHOULD_PATTERNS
    assert new.RECOMMENDATION_PHRASES == old.RECOMMENDATION_PHRASES
    assert new.DRAFT_DIAGNOSIS_PHRASES == old.DRAFT_DIAGNOSIS_PHRASES
    assert new.DISCLAIMER_PHRASE == old.DISCLAIMER_PHRASE
    assert new.SUMMARY_DRAFT_REASON == old.SUMMARY_DRAFT_REASON
    assert new.DRAFT_FILTER_REASON == old.DRAFT_FILTER_REASON
    assert old._RECOMMENDATION_REFERRAL_RE.pattern == new.REFERRAL_PATTERN
    legacy_patterns = (*old_dim._CRITERION_PATTERNS, *old_dim._BLOCKED_NAME_TOKENS)
    assert [(p.pattern, p.flags) for p in new.CRITERION_PATTERNS] == [
        (p.pattern, p.flags) for p in legacy_patterns
    ]


def test_helpers_match_legacy() -> None:
    from psychtool.core import citecheck as old

    for text in ALL_TEXTS:
        assert new.split_draft_sentences(text) == old.split_draft_sentences(text)
    for ordinal, text in ((1, "a"), (2, "b c"), (30, "好的。")):
        assert new.make_sentence_id("history", ordinal, text) == old.make_sentence_id(
            "history", ordinal, text
        )
    for section_id, title in (("summary", None), ("x", " Summary "), ("x", ""), ("x", None)):
        assert new.is_summary_section(section_id, title) == old.is_summary_section(
            section_id, title
        )
    for section_id in ("clinical_impressions", "recommendations", "summary", "history", ""):
        assert new.is_clinician_authored_section_id(
            section_id
        ) == old.is_clinician_authored_section_id(section_id)


def _evidence_map() -> dict[str, str]:
    from psychtool_next.domain.extract import RuleExtractor
    from psychtool_next.domain.material import Material, Passage

    out: dict[str, str] = {}
    for case_id, material_id, version, provider, passages in fixture_materials():
        material = Material(
            id=material_id,
            case_id=case_id,
            version=version,
            title=material_id,
            provider=provider or "unknown",
            date="",
            passages=tuple(Passage(id=p, text=t) for p, t in passages),
        )
        for cand in RuleExtractor().extract(material):
            out[cand.id] = cand.quote
    return out


def _fixture_drafts() -> list[str]:
    drafts = []
    for _case, _mid, _ver, _prov, passages in fixture_materials():
        texts = [text for _pid, text in passages]
        drafts.append(" ".join(texts[:3]))
        drafts.append(texts[0] + " An unrelated unsourced sentence follows here.")
    return drafts


def _legacy_verdict(**kw: object) -> object:
    from psychtool_next.adapters import legacy_core

    to_old = [
        legacy_core.CiteSentence(s.sentence_id, s.ordinal, s.text, tuple(s.evidence_ids), s.state)
        for s in kw.pop("existing")  # type: ignore[attr-defined]
    ]
    provided = kw.pop("provided")
    old_provided = (
        None
        if provided is None
        else [
            legacy_core.CiteSentence(s.sentence_id, s.ordinal, s.text, s.evidence_ids, s.state)
            for s in provided  # type: ignore[attr-defined]
        ]
    )
    return legacy_core.cite_check(existing=to_old, provided=old_provided, **kw)  # type: ignore[arg-type]


def _same(verdict: new.CiteVerdict, legacy: object) -> bool:
    got = [(s.sentence_id, s.ordinal, s.text, s.evidence_ids, s.state) for s in verdict.sentences]
    want = [
        (s.sentence_id, s.ordinal, s.text, tuple(s.evidence_ids), s.state)
        for s in legacy.sentences  # type: ignore[attr-defined]
    ]
    return (
        got == want
        and verdict.blocked == legacy.blocked  # type: ignore[attr-defined]
        and verdict.detail == legacy.detail  # type: ignore[attr-defined]
    )


def _run_both(
    text: str,
    *,
    section_id: str = "history",
    title: str = "History",
    clinician: bool = False,
    evidence: dict[str, str] | None = None,
    known: tuple[str, ...] = (),
    existing: tuple[CiteSentence, ...] = (),
    uploaded: tuple[str, ...] = (),
    provided: tuple[CiteSentence, ...] | None = None,
) -> tuple[new.CiteVerdict, object]:
    kwargs = {
        "section_id": section_id,
        "title": title,
        "text": text,
        "clinician_authored": clinician,
        "evidence": evidence or {},
        "known_evidence_ids": list(known),
        "existing": existing,
        "uploaded_texts": uploaded,
        "provided": provided,
    }
    got = new.cite_check(**kwargs)  # type: ignore[arg-type]
    return got, _legacy_verdict(**kwargs)


@pytest.mark.parametrize(("section_id", "title", "clinician"), SECTIONS)
def test_cite_check_from_text_matches_legacy(
    section_id: str, title: str | None, clinician: bool
) -> None:
    evidence = _evidence_map()
    assert len(evidence) > 10
    for text in ALL_TEXTS + tuple(_fixture_drafts()):
        got, legacy = _run_both(
            text,
            section_id=section_id,
            title=title or "",
            clinician=clinician,
            evidence=evidence,
            known=tuple(evidence),
        )
        assert _same(got, legacy), text


def test_cite_check_some_fixture_draft_is_actually_cited() -> None:
    evidence = _evidence_map()
    cited = 0
    for text in _fixture_drafts():
        got, legacy = _run_both(text, evidence=evidence, known=tuple(evidence))
        assert _same(got, legacy)
        cited += sum(1 for s in got.sentences if s.evidence_ids)
    assert cited > 0


def test_cite_check_existing_states_match_legacy() -> None:
    evidence = _evidence_map()
    quote = next(iter(evidence.values()))
    ev_id = next(iter(evidence))
    text = f"{quote}. The client is one of the most outgoing students in the class."
    first = new.split_draft_sentences(text)
    for state in ("verified", "my_judgment", "needs_review", "unverified"):
        for ids in ((ev_id,), (), ("other",)):
            existing = tuple(
                CiteSentence(new.make_sentence_id("history", n, s), n, s, ids, state)
                for n, s in enumerate(first, start=1)
            )
            got, legacy = _run_both(
                text, evidence=evidence, known=tuple(evidence), existing=existing
            )
            assert _same(got, legacy), (state, ids)
    # Matched by (ordinal, text) when the id differs.
    renamed = (CiteSentence("old-id", 2, first[1], (), "my_judgment"),)
    got, legacy = _run_both(text, evidence=evidence, known=tuple(evidence), existing=renamed)
    assert _same(got, legacy)
    assert got.sentences[1].state == "my_judgment"


def test_cite_check_provided_sentences_match_legacy() -> None:
    evidence = {"ev1": "The teacher notes the client looks out the window."}
    known = ("ev1", "ev_old")
    cases: list[tuple[CiteSentence, ...]] = [
        (CiteSentence("ignored", 1, "  A claimed sentence.  ", (), "verified"),),
        (CiteSentence("x", 1, "Cited one.", ("ev1", "ev1", "ev_old"), "verified"),),
        (CiteSentence("x", 5, "Mine.", (), "my_judgment"),),
        (
            CiteSentence("a", 1, "First.", ("ev1",), "needs_review"),
            CiteSentence("b", 2, "Second.", (), "unverified"),
        ),
        (),
    ]
    for provided in cases:
        got, legacy = _run_both(
            "A claimed sentence. Cited one.",
            evidence=evidence,
            known=known,
            provided=provided,
        )
        assert _same(got, legacy)
        if provided and provided[0].text.strip() == "A claimed sentence.":
            # A caller cannot mark an unsourced sentence verified.
            assert got.sentences[0].state == "unverified"


def test_cite_check_provided_errors_match_legacy() -> None:
    evidence = {"ev1": "The teacher notes the client looks out the window."}
    bad_cases = [
        (CiteSentence("x", 1, "Cited.", ("unknown",), "needs_review"),),
        (CiteSentence("x", 1, "   ", (), "needs_review"),),
        (CiteSentence("x", 1, "", (), "needs_review"),),
    ]
    for provided in bad_cases:
        with pytest.raises(ValueError, match=r".") as new_err:
            _run_both("t", evidence=evidence, known=("ev1",), provided=provided)
        # _run_both calls the new function first; run legacy separately for its message.
        with pytest.raises(ValueError, match=r".") as old_err:
            _legacy_verdict(
                section_id="history",
                title="History",
                text="t",
                clinician_authored=False,
                evidence=evidence,
                known_evidence_ids=["ev1"],
                existing=(),
                uploaded_texts=(),
                provided=provided,
            )
        assert str(new_err.value) == str(old_err.value)


def test_ordinal_below_one_is_rejected_like_legacy() -> None:
    from psychtool.core.citecheck import DraftSentence

    with pytest.raises(ValueError, match="ordinal"):
        DraftSentence(sentence_id="x", ordinal=0, text="t")
    with pytest.raises(ValueError, match="ordinal"):
        CiteSentence("x", 0, "t", (), "unverified")


# --- ADR 0021 behaviour, asserted on the new code directly ------------------------


@pytest.mark.parametrize("text", BLOCKED_REFERRAL[:13])
def test_summary_blocks_narrowed_referral_stems(text: str) -> None:
    assert new.check_draft_text("summary", text) == new.SUMMARY_DRAFT_REASON


def test_four_words_between_refer_and_to_is_not_a_referral() -> None:
    text = "refer one two three four to the tutor"
    assert new.recommendation_fragment(text) is None
    assert new.check_draft_text("summary", text) is None


@pytest.mark.parametrize("text", ALLOWED_REFERENCE[:3])
def test_summary_allows_adr_false_positive_phrases(text: str) -> None:
    assert new.check_draft_text("summary", text) is None


def test_bare_refer_is_not_a_stem() -> None:
    assert "refer" not in new.RECOMMENDATION_STEMS
    assert new.check_draft_text("summary", "Please refer.") is None


def test_treatment_plan_is_blocked() -> None:
    assert "treatment plan" in new.RECOMMENDATION_PHRASES
    assert (
        new.check_draft_text("summary", "A treatment plan is on file.") == new.SUMMARY_DRAFT_REASON
    )


@pytest.mark.parametrize("text", STILL_BLOCKED_PENDING)
def test_pending_validation_phrases_stay_blocked(text: str) -> None:
    """ADR 0021: 待验证 phrases are not relaxed here; the psychologist decides."""
    assert new.recommendation_fragment(text) is not None
    assert new.check_draft_text("summary", text) == new.SUMMARY_DRAFT_REASON
    assert new.check_draft_text("history", text) is None


def test_blocked_draft_is_refused_never_rewritten() -> None:
    text = "I recommend weekly tutoring. The client sleeps late."
    verdict = new.cite_check(
        section_id="summary",
        title="Summary",
        text=text,
        clinician_authored=False,
        evidence={},
        known_evidence_ids=[],
        existing=[],
        uploaded_texts=[],
        provided=None,
    )
    assert verdict.blocked is True
    assert verdict.detail == new.SUMMARY_DRAFT_REASON
    assert [s.text for s in verdict.sentences] == new.split_draft_sentences(text)
    assert "recommend" in verdict.sentences[0].text
    assert not hasattr(verdict, "text")
