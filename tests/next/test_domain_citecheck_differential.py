"""Differential tests: ``psychtool_next.domain.citecheck`` against recorded legacy output.

Task 6.12 (Requirements 10.3, 10.5), switched to Oracle_Fixtures in casemoor-rename
task 3.1 (Requirements 3.1, 3.2). The legacy outputs are recorded in
``tests/fixtures/oracle/citecheck-*.json``; nothing here imports the legacy package.
There is no allowlist: the rebuilt code must decide identically on every recorded
input, including the ordinary phrases ADR 0021 documents as still blocked (待验证).
Those are asserted as blocked here on purpose; do not relax them without the
psychologist.
"""

from __future__ import annotations

from typing import Any

import pytest
from psychtool_next.domain import citecheck as new
from psychtool_next.domain.citecheck import CiteSentence
from tests.next import oracle_fixtures as oracle
from tests.next.domain_corpus import fixture_texts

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


_CHECK_DRAFT = oracle.load("citecheck-check_draft_text")
_CITE_FROM_TEXT = oracle.load("citecheck-cite_check_from_text")

# Number of comparisons the differential tests made against legacy before the legacy
# package was retired (task 3.1). The recorded fixtures must never hold fewer.
RECORDED_CASE_FLOOR = {
    "citecheck-check_draft_text": 6183,
    "citecheck-recommendation_fragment": 229,
    "citecheck-diagnostic_fragment": 687,
    "citecheck-constants": 9,
    "citecheck-split_draft_sentences": 229,
    "citecheck-make_sentence_id": 3,
    "citecheck-is_summary_section": 4,
    "citecheck-is_clinician_authored_section_id": 5,
    "citecheck-cite_check_from_text": 2259,
    "citecheck-cite_check_fixture_drafts": 22,
    "citecheck-cite_check_existing": 13,
    "citecheck-cite_check_provided": 5,
    "citecheck-cite_check_provided_errors": 3,
    "citecheck-draft_sentence_ordinal": 1,
}


def _evidence_map() -> dict[str, str]:
    """Evidence of the synthetic fixture materials, recorded with the oracle outputs."""
    (case,) = oracle.load("citecheck-evidence_map")
    return dict(oracle.decode(case.output))


def _new_constant(name: str) -> object:
    if name == "REFERRAL_PATTERN":
        return new.REFERRAL_PATTERN
    if name == "CRITERION_PATTERNS":
        return [(p.pattern, p.flags) for p in new.CRITERION_PATTERNS]
    return getattr(new, name)


def _view(verdict: new.CiteVerdict) -> tuple[object, ...]:
    sentences = tuple(
        (s.sentence_id, s.ordinal, s.text, s.evidence_ids, s.state) for s in verdict.sentences
    )
    return (sentences, verdict.blocked, verdict.detail)


def _run(inp: dict[str, Any], evidence: dict[str, str]) -> new.CiteVerdict:
    """Run the rebuilt ``cite_check`` on one recorded input."""
    if inp["fixture_evidence"]:
        used, known = evidence, list(evidence)
    else:
        used, known = inp["evidence"] or {}, list(inp["known"])
    provided = inp["provided"]
    return new.cite_check(
        section_id=inp["section_id"],
        title=inp["title"],
        text=inp["text"],
        clinician_authored=inp["clinician_authored"],
        evidence=used,
        known_evidence_ids=known,
        existing=tuple(CiteSentence(*s) for s in inp["existing"]),
        uploaded_texts=inp["uploaded"],
        provided=None if provided is None else tuple(CiteSentence(*s) for s in provided),
    )


def _assert_cite_cases(cases: list[oracle.Case]) -> None:
    evidence = _evidence_map()
    assert cases
    for case in cases:
        got = oracle.encode(_view(_run(case.input, evidence)))
        assert got == case.output, case.input["text"]


# --- tests ----------------------------------------------------------------------


def test_corpus_covers_every_adr_phrase_and_fixtures() -> None:
    assert len(BLOCKED_REFERRAL) >= 11
    assert len(STILL_BLOCKED_PENDING) == 4
    assert len(ALL_TEXTS) > len(CURATED) + 20


def test_recorded_case_counts_do_not_shrink() -> None:
    for name, floor in RECORDED_CASE_FLOOR.items():
        assert len(oracle.load(name)) >= floor, name


@pytest.mark.parametrize("uploaded", UPLOADED_VARIANTS)
@pytest.mark.parametrize(("section_id", "title", "clinician"), SECTIONS)
def test_check_draft_text_matches_legacy(
    section_id: str, title: str | None, clinician: bool, uploaded: tuple[str, ...]
) -> None:
    key = (section_id, title, clinician, uploaded)
    cases = [
        c
        for c in _CHECK_DRAFT
        if (
            c.input["section_id"],
            c.input["title"],
            c.input["clinician_authored"],
            c.input["uploaded_texts"],
        )
        == key
    ]
    assert len(cases) >= len(ALL_TEXTS)
    for case in cases:
        text = case.input["text"]
        got = new.check_draft_text(
            section_id, text, uploaded, clinician_authored=clinician, title=title
        )
        assert oracle.encode(got) == case.output, text


def test_recommendation_and_diagnostic_fragments_match_legacy() -> None:
    for case in oracle.load("citecheck-recommendation_fragment"):
        assert oracle.encode(new.recommendation_fragment(case.input)) == case.output, case.input
    for case in oracle.load("citecheck-diagnostic_fragment"):
        text, uploaded = case.input["text"], case.input["uploaded_texts"]
        assert oracle.encode(new.diagnostic_fragment(text, uploaded)) == case.output, text


def test_lists_and_reasons_match_legacy() -> None:
    cases = oracle.load("citecheck-constants")
    assert {c.input for c in cases} >= {"RECOMMENDATION_STEMS", "CRITERION_PATTERNS"}
    for case in cases:
        assert oracle.encode(_new_constant(case.input)) == case.output, case.input


def test_helpers_match_legacy() -> None:
    for case in oracle.load("citecheck-split_draft_sentences"):
        assert oracle.encode(new.split_draft_sentences(case.input)) == case.output
    for case in oracle.load("citecheck-make_sentence_id"):
        ordinal, text = case.input
        assert oracle.encode(new.make_sentence_id("history", ordinal, text)) == case.output
    for case in oracle.load("citecheck-is_summary_section"):
        assert oracle.encode(new.is_summary_section(*case.input)) == case.output
    for case in oracle.load("citecheck-is_clinician_authored_section_id"):
        assert oracle.encode(new.is_clinician_authored_section_id(case.input)) == case.output


@pytest.mark.parametrize(("section_id", "title", "clinician"), SECTIONS)
def test_cite_check_from_text_matches_legacy(
    section_id: str, title: str | None, clinician: bool
) -> None:
    assert len(_evidence_map()) > 10
    key = (section_id, title or "", clinician)
    cases = [
        c
        for c in _CITE_FROM_TEXT
        if (c.input["section_id"], c.input["title"], c.input["clinician_authored"]) == key
    ]
    assert len(cases) >= len(ALL_TEXTS)
    _assert_cite_cases(cases)


def test_cite_check_some_fixture_draft_is_actually_cited() -> None:
    evidence = _evidence_map()
    cases = oracle.load("citecheck-cite_check_fixture_drafts")
    _assert_cite_cases(cases)
    cited = sum(
        1 for c in cases for s in _run(c.input, evidence).sentences if s.evidence_ids
    )
    assert cited > 0


def test_cite_check_existing_states_match_legacy() -> None:
    cases = oracle.load("citecheck-cite_check_existing")
    _assert_cite_cases(cases)
    # Matched by (ordinal, text) when the id differs: the last recorded case.
    renamed = cases[-1]
    assert renamed.input["existing"][0][0] == "old-id"
    got = _run(renamed.input, _evidence_map())
    assert got.sentences[1].state == "my_judgment"


def test_cite_check_provided_sentences_match_legacy() -> None:
    cases = oracle.load("citecheck-cite_check_provided")
    _assert_cite_cases(cases)
    for case in cases:
        provided = case.input["provided"]
        if provided and provided[0][2].strip() == "A claimed sentence.":
            # A caller cannot mark an unsourced sentence verified.
            assert _run(case.input, {}).sentences[0].state == "unverified"


def test_cite_check_provided_errors_match_legacy() -> None:
    cases = oracle.load("citecheck-cite_check_provided_errors")
    assert cases
    for case in cases:
        assert case.output["$error"] == "ValueError"
        assert oracle.outcome(lambda inp=case.input: _run(inp, {})) == case.output


def test_ordinal_below_one_is_rejected_like_legacy() -> None:
    (case,) = oracle.load("citecheck-draft_sentence_ordinal")
    assert case.output["$error"] == "ValueError"
    assert "ordinal" in case.output["message"]
    with pytest.raises(ValueError, match="ordinal"):
        CiteSentence("x", case.input, "t", (), "unverified")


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
