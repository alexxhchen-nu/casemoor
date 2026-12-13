"""Example tests for StoreModelOutput and SaveSection (R5.2, R5.4). Property tests are 6.6."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from psychtool_next.adapters.store import CaseStore, InvalidIdentifierError
from psychtool_next.application.sections import (
    ACTION_SAVE,
    ACTION_STORE_MODEL_OUTPUT,
    SectionService,
)
from psychtool_next.domain.section import GenerationRefused, SectionError


@pytest.fixture
def store(tmp_path: Path) -> Iterator[CaseStore]:
    with CaseStore(tmp_path / "cases.sqlite3") as s:
        s.create_case("alpha", "Alpha")
        s.create_case("beta", "Beta")
        s.add_material("alpha", id="m1", version=1, kind="txt", text_hash="a" * 64)
        s.add_claim("alpha", id="c1", material_id="m1", span=(0, 1), text="x", status="open")
        yield s


@pytest.fixture
def service(store: CaseStore) -> SectionService:
    return SectionService(store)


def test_model_output_overwrites_approved_text_as_unsaved_unapproved(
    store: CaseStore, service: SectionService
) -> None:
    service.save_section("alpha", "history", "old text", actor="clinician")
    store.put_section(
        "alpha", id="history", key="history", text="old text", saved=True, approval=True,
        updated_at="t",
    )  # fmt: skip
    result = service.store_model_output(
        "alpha", "history", "generated", source_claim_ids=["c1", "c1"], actor="model"
    )
    row = store.get_section("alpha", "history")
    assert row is not None
    assert (row.text, row.saved, row.approval) == ("generated", False, False)
    assert not result.state.saved and not result.state.approved
    assert result.source_claim_ids == ("c1",)
    assert store.list_audit("alpha")[-1].action == ACTION_STORE_MODEL_OUTPUT


def test_model_output_refused_for_clinician_authored_section(
    store: CaseStore, service: SectionService
) -> None:
    with pytest.raises(GenerationRefused):
        service.store_model_output("alpha", "recommendations", "text", actor="model")
    assert store.get_section("alpha", "recommendations") is None
    assert store.list_audit("alpha") == []


def test_model_output_with_unknown_or_foreign_claim_writes_nothing(
    store: CaseStore, service: SectionService
) -> None:
    with pytest.raises(SectionError):
        service.store_model_output("beta", "history", "t", source_claim_ids=["c1"], actor="model")
    assert store.get_section("beta", "history") is None
    assert store.list_audit("beta") == []


def test_save_round_trip_adds_one_audit_entry(store: CaseStore, service: SectionService) -> None:
    before = len(store.list_audit("alpha"))
    service.save_section("alpha", "history", "final text", actor="clinician")
    row = store.get_section("alpha", "history")
    assert row is not None
    assert (row.text, row.saved, row.approval) == ("final text", True, False)
    audit = store.list_audit("alpha")
    assert len(audit) == before + 1
    assert audit[-1].action == ACTION_SAVE
    assert store.verify_audit_chain("alpha")


def test_save_with_changed_text_clears_approval_and_same_text_keeps_it(
    store: CaseStore, service: SectionService
) -> None:
    service.save_section("alpha", "history", "text", actor="clinician")
    store.put_section(
        "alpha", id="history", key="history", text="text", saved=True, approval=True,
        updated_at="t",
    )  # fmt: skip
    service.save_section("alpha", "history", "text", actor="clinician")
    kept = store.get_section("alpha", "history")
    assert kept is not None and kept.approval
    service.save_section("alpha", "history", "changed", actor="clinician")
    cleared = store.get_section("alpha", "history")
    assert cleared is not None and not cleared.approval and cleared.saved


def test_save_with_bad_actor_shape_is_rejected_by_the_store(service: SectionService) -> None:
    with pytest.raises(InvalidIdentifierError):
        service.save_section("alpha", "history", "t", actor="free text with spaces")
