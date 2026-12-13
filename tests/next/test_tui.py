"""Dashboard tests: pure view model plus Textual pilot runs (R7).

No async plugin is installed, so pilot runs use ``asyncio.run`` as the legacy
dashboard tests do.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from textual.widgets import DataTable, Static

from psychtool_next.adapters.store import CaseStore
from psychtool_next.domain.egress import EgressState, content_hash
from psychtool_next.interfaces.tui.app import DashApp
from psychtool_next.interfaces.tui.viewmodel import (
    NO_DRAFTS,
    load_dashboard,
    section_state,
    set_claim_status,
)

CASE = "case-a"


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "cases.db"
    with CaseStore(path) as store:
        store.create_case(CASE, "Case A")
        store.add_material(CASE, id="m1", version=1, kind="case", text_hash="h")
        store.add_claim(
            CASE,
            id="c1",
            material_id="m1",
            span=(0, 5),
            text="Sleep is hard.",
            status="pending",
            provider_role="self_report",
        )
        store.add_claim(CASE, id="c2", material_id="m1", span=(6, 9), text="Ate.", status="pending")
        store.put_section(
            CASE,
            id="background",
            key="background",
            text="Draft text.",
            saved=False,
            approval=False,
            updated_at="2026-01-01T00:00:00+00:00",
        )
        store.save_staged(
            CASE,
            id="r1",
            content="x",
            content_hash=content_hash("x"),
            destination="http://localhost/fake-transport",
            source_versions=(("m1", 1),),
            state=EgressState.PREPARED,
        )
    return path


def _run(db: Path, scenario: Callable[[DashApp, object], Awaitable[None]]) -> None:
    async def go() -> None:
        app = DashApp(db, CASE)
        async with app.run_test() as pilot:
            await pilot.pause()
            await scenario(app, pilot)

    asyncio.run(go())


# --- view model ------------------------------------------------------------------------


def test_view_model_reads_claims_sections_and_staged_requests(db: Path) -> None:
    with CaseStore(db) as store:
        model = load_dashboard(store, CASE)
    assert model is not None
    assert [(c.id, c.status, c.role) for c in model.claims] == [
        ("c1", "pending", "self_report"),
        ("c2", "pending", ""),
    ]
    assert [(s.key, s.state) for s in model.sections] == [("background", "unsaved draft")]
    assert [(r.id, r.state, len(r.short_hash)) for r in model.staged] == [("r1", "prepared", 12)]
    assert model.summary["claims"] == {"pending": 2}
    assert model.summary["claims_unverified"] == 2
    assert model.summary["staged_requests"] == {"prepared": 1}
    assert "[background] (unsaved draft)" in model.drafts_text


def test_view_model_of_an_unknown_case_is_none(db: Path) -> None:
    with CaseStore(db) as store:
        assert load_dashboard(store, "nope") is None


def test_empty_case_has_no_drafts_text(tmp_path: Path) -> None:
    with CaseStore(tmp_path / "e.db") as store:
        store.create_case(CASE, "Empty")
        model = load_dashboard(store, CASE)
    assert model is not None
    assert model.drafts_text == NO_DRAFTS
    assert model.summary["claims_unverified"] == 0


def test_section_state_names() -> None:
    assert section_state(saved=True, approval=True) == "approved"
    assert section_state(saved=True, approval=False) == "saved"
    assert section_state(saved=False, approval=False) == "unsaved draft"


def test_set_claim_status_writes_status_and_one_audit_entry(db: Path) -> None:
    with CaseStore(db) as store:
        set_claim_status(store, CASE, "c1", "verified")
        claim = store.get_claim(CASE, "c1")
        assert claim is not None
        assert claim.status == "verified"
        assert [a.action for a in store.list_audit(CASE)] == ["claim.set_status"]
        assert store.verify_audit_chain(CASE)
        with pytest.raises(ValueError, match="unknown claim status"):
            set_claim_status(store, CASE, "c1", "approved")


# --- pilot -------------------------------------------------------------------------------


def test_dashboard_mounts_and_fills_every_tab(db: Path) -> None:
    async def scenario(app: DashApp, pilot: object) -> None:
        assert app.query_one("#claims-table", DataTable).row_count == 2
        assert app.query_one("#staged-table", DataTable).row_count == 1
        assert '"claims_unverified": 2' in str(app.query_one("#review-text", Static).render())
        assert "Draft text." in str(app.query_one("#drafts-text", Static).render())

    _run(db, scenario)


def test_verify_key_sets_the_selected_claim_and_refreshes(db: Path) -> None:
    async def scenario(app: DashApp, pilot: object) -> None:
        await pilot.press("v")  # type: ignore[attr-defined]
        await pilot.pause()  # type: ignore[attr-defined]
        table = app.query_one("#claims-table", DataTable)
        assert table.get_row_at(0)[1] == "verified"
        assert table.get_row_at(1)[1] == "pending"
        assert '"claims_unverified": 1' in str(app.query_one("#review-text", Static).render())

    _run(db, scenario)
    with CaseStore(db) as store:
        claim = store.get_claim(CASE, "c1")
        assert claim is not None
        assert claim.status == "verified"


def test_dashboard_for_a_missing_case_shows_a_notice(tmp_path: Path) -> None:
    CaseStore(tmp_path / "x.db").close()

    async def go() -> None:
        app = DashApp(tmp_path / "x.db", "nope")
        async with app.run_test() as pilot:
            await pilot.pause()
            assert app.query_one("#claims-table", DataTable).row_count == 0
            assert "个案不存在" in str(app.query_one("#review-text", Static).render())

    asyncio.run(go())
