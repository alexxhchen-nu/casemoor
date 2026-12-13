"""Dashboard (R7; ADR 0006): claims, review summary, drafts and egress requests.

Same palette and tabs as the legacy dashboard. It reads one case from the v2
store and writes only claim status changes. Rows and counts come from
``viewmodel``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Final

from textual.app import App, ComposeResult
from textual.widgets import DataTable, Footer, Header, Static, TabbedContent, TabPane

from psychtool_next.adapters.store import CaseStore, StoreError
from psychtool_next.interfaces.tui.viewmodel import (
    DashboardModel,
    load_dashboard,
    set_claim_status,
)

CSS: Final = """
Header {
    background: #1F2430;
    color: #FAF8F2;
}
Footer {
    background: #1F2430;
    color: #FAF8F2;
}
DataTable > .datatable--header {
    background: #4C6EF5;
    color: #FAF8F2;
}
"""


class DashApp(App[None]):
    CSS = CSS
    TITLE = "psychtool"
    BINDINGS = [  # noqa: RUF012
        ("v", "verify", "核对通过"),
        ("c", "conflict", "冲突已查看"),
        ("p", "pending", "待核对"),
    ]

    def __init__(self, db_path: str | Path, case_id: str) -> None:
        super().__init__()
        self._db_path = Path(db_path)
        self._case_id = case_id
        self._store: CaseStore | None = None

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        with TabbedContent("候选陈述", "审阅", "草稿", "外发请求"):
            with TabPane("候选陈述", id="claims"):
                yield DataTable(id="claims-table", cursor_type="row")
            with TabPane("审阅", id="review"):
                yield Static(id="review-text")
            with TabPane("草稿", id="drafts"):
                yield Static(id="drafts-text")
            with TabPane("外发请求", id="egress"):
                yield DataTable(id="staged-table", cursor_type="row")
        yield Footer()

    def on_mount(self) -> None:
        self._store = CaseStore(self._db_path)
        self.sub_title = f"个案 {self._case_id}"
        self._reload()

    def on_unmount(self) -> None:
        if self._store is not None:
            self._store.close()
            self._store = None

    def _model(self) -> DashboardModel | None:
        if self._store is None:
            return None
        try:
            return load_dashboard(self._store, self._case_id)
        except StoreError:
            return None

    def _reload(self) -> None:
        model = self._model()
        claims = self.query_one("#claims-table", DataTable)
        claims.clear(columns=True)
        claims.add_columns("id", "状态", "归属", "陈述")
        staged = self.query_one("#staged-table", DataTable)
        staged.clear(columns=True)
        staged.add_columns("id", "状态", "目的地", "哈希")
        if model is None:
            self.query_one("#review-text", Static).update("（个案不存在）")  # noqa: RUF001
            self.query_one("#drafts-text", Static).update("（个案不存在）")  # noqa: RUF001
            return
        for c in model.claims:
            claims.add_row(c.id, c.status, c.role, c.text, key=c.id)
        for r in model.staged:
            staged.add_row(r.id, r.state, r.destination, r.short_hash, key=r.id)
        self.query_one("#review-text", Static).update(
            json.dumps(model.summary, ensure_ascii=False, indent=2)
        )
        self.query_one("#drafts-text", Static).update(model.drafts_text)

    def _selected_claim_id(self) -> str | None:
        table = self.query_one("#claims-table", DataTable)
        if table.row_count == 0:
            return None
        row_key = table.coordinate_to_cell_key(table.cursor_coordinate).row_key
        return str(row_key.value) if row_key.value is not None else None

    def action_verify(self) -> None:
        self._set_status("verified")

    def action_conflict(self) -> None:
        self._set_status("conflict-viewed")

    def action_pending(self) -> None:
        self._set_status("pending")

    def _set_status(self, status: str) -> None:
        claim_id = self._selected_claim_id()
        if claim_id is None or self._store is None:
            return
        try:
            set_claim_status(self._store, self._case_id, claim_id, status)
        except StoreError:
            return
        self._reload()
