"""Example tests for section state (R5.3; Property 13 is task 4.6)."""

from __future__ import annotations

import pytest

from psychtool_next.domain.section import (
    REASON_CLINICIAN_AUTHORED,
    REASON_EMPTY_TEXT,
    REASON_NOT_SAVED,
    REASON_REVIEWER_REQUIRED,
    GenerationRefused,
    SectionError,
    SectionState,
    check_generation,
    draft_from_model_output,
    is_clinician_authored,
)


def _approved(text: str = "Synthetic text.") -> SectionState:
    return SectionState(key="history", text=text).save().approve()


def test_changed_text_clears_approval_and_marks_unsaved() -> None:
    edited = _approved().edit("Synthetic edited text.")
    assert edited.text == "Synthetic edited text."
    assert not edited.approved
    assert not edited.saved
    assert edited.status == "draft"


def test_edit_clears_reviewer() -> None:
    state = SectionState(key="findings", text="x", review_gate="licensed_clinician")
    approved = state.save().approve("Synthetic Reviewer")
    assert approved.reviewer == "Synthetic Reviewer"
    assert approved.edit("y").reviewer is None


def test_identical_edit_is_a_no_op() -> None:
    approved = _approved()
    assert approved.edit("Synthetic text.") == approved
    assert approved.edit("Synthetic text.").approved


def test_edit_of_saved_section_marks_unsaved() -> None:
    saved = SectionState(key="history", text="a").save()
    assert saved.saved
    assert not saved.edit("b").saved


def test_approve_requires_saved() -> None:
    with pytest.raises(SectionError) as info:
        SectionState(key="history", text="a").approve()
    assert info.value.reason == REASON_NOT_SAVED


def test_approve_after_edit_requires_save_again() -> None:
    edited = _approved().edit("changed")
    with pytest.raises(SectionError):
        edited.approve()
    assert edited.save().approve().approved


def test_approve_rejects_empty_text() -> None:
    with pytest.raises(SectionError) as info:
        SectionState(key="history", text="  ").save().approve()
    assert info.value.reason == REASON_EMPTY_TEXT


def test_licensed_clinician_gate_requires_reviewer() -> None:
    state = SectionState(key="findings", text="x", review_gate="licensed_clinician").save()
    for reviewer in (None, "", "   "):
        with pytest.raises(SectionError) as info:
            state.approve(reviewer)
        assert info.value.reason == REASON_REVIEWER_REQUIRED
    assert state.approve(" Dr. Synthetic ").reviewer == "Dr. Synthetic"


def test_save_sets_flag_only() -> None:
    state = SectionState(key="history", text="a")
    saved = state.save()
    assert saved.saved and not saved.approved and saved.text == "a"


def test_status_labels() -> None:
    assert SectionState(key="history").status == "empty"
    assert SectionState(key="history", text="a").status == "draft"
    assert _approved().status == "approved"


def test_model_output_is_unsaved_and_unapproved() -> None:
    draft = draft_from_model_output("history", "Generated synthetic text.")
    assert draft.text == "Generated synthetic text."
    assert not draft.saved
    assert not draft.approved
    assert draft.status == "draft"


def test_model_output_replacing_approved_section_does_not_inherit_approval() -> None:
    previous = _approved()
    draft = draft_from_model_output(previous.key, "Generated synthetic text.")
    assert previous.approved
    assert not draft.approved and not draft.saved


@pytest.mark.parametrize("key", ["clinical_impressions", "recommendations"])
def test_generation_refused_for_clinician_written_keys(key: str) -> None:
    assert check_generation(key) == REASON_CLINICIAN_AUTHORED
    with pytest.raises(GenerationRefused) as info:
        draft_from_model_output(key, "Generated synthetic text.")
    assert info.value.reason == REASON_CLINICIAN_AUTHORED
    assert str(info.value) == REASON_CLINICIAN_AUTHORED


def test_refusal_reason_never_contains_text_or_key() -> None:
    with pytest.raises(GenerationRefused) as info:
        draft_from_model_output("recommendations", "secret synthetic words")
    assert "secret" not in str(info.value)
    assert "recommendations" not in str(info.value)


def test_content_types_make_a_section_clinician_written() -> None:
    assert is_clinician_authored("custom", frozenset({"diagnostic_conclusion"}))
    assert is_clinician_authored("custom", frozenset({"recommendation"}))
    with pytest.raises(GenerationRefused):
        draft_from_model_output("custom", "x", content_types=frozenset({"recommendation"}))


def test_other_sections_and_review_gate_do_not_block_generation() -> None:
    for key in ("history", "findings", "summary", "header"):
        assert check_generation(key) is None
    # The licensed_clinician gate is about approval, not authorship.
    draft = draft_from_model_output("findings", "x", review_gate="licensed_clinician")
    assert draft.review_gate == "licensed_clinician"
    assert check_generation("findings", frozenset({"source_fact"})) is None
