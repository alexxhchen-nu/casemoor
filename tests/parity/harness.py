"""Implementation adapter for the Parity_Suite.

The parity tests talk to an implementation only through the adapter. The default
is now ``NewHarness``, the New_System adapter: it wraps
``psychtool_next.interfaces.server.create_app`` (served in process through
``TestClient``) and a few helpers for seeding and crash simulation.

``Harness`` (the Legacy_System adapter around ``psychtool.server.app.create_app``) is
kept importable only until casemoor-rename task 3.3 removes it with ``psychtool/``.
It is reachable only by setting ``PSYCHTOOL_IMPL=legacy`` and is no longer part of
any default run. Its legacy imports are all inside methods, so importing this
module needs no legacy package.

Only synthetic data is used. Fixture text comes from
``fixtures/case_a001/materials`` (synthetic participant A and related notes).
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pytest

IMPL_ENV = "PSYCHTOOL_IMPL"
VALID_IMPLS = ("legacy", "new")
REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_MATERIALS = REPO_ROOT / "fixtures" / "case_a001" / "materials"

# Environment variables read by the legacy config loader. Cleared before each
# test so a developer's shell cannot change what is recorded.
_CONFIG_ENV = (
    "PSYCHTOOL_BASE_URL",
    "PSYCHTOOL_MODEL",
    "PSYCHTOOL_JUDGE_MODEL",
    "PSYCHTOOL_DATA_TIER",
    "PSYCHTOOL_API_KEY",
    "PSYCHTOOL_REDACT",
    "PSYCHTOOL_TRANSPORT",
    "PSYCHTOOL_PROFILE",
    "PSYCHTOOL_DEBUG_TRACEBACKS",
)

LOCAL_BASE_URL = "http://127.0.0.1:11434/v1"

# Seconds-free child script: take the production send lock and end the
# process without releasing it, as a crashed server would.
_CRASH_CHILD = """
import os, sys
from psychtool.core.egress_store import egress_send_lock
from psychtool.store.sqlite_store import SqliteStore

db, case_id, request_id = sys.argv[1:4]
case = SqliteStore(db).case(case_id)
egress_send_lock(case, request_id)
os._exit(0)
"""


def select_impl() -> str:
    """Return the selected implementation name, rejecting unknown values.

    The default is ``new``. ``legacy`` is a temporary opt-in until task 3.3.
    """
    value = os.environ.get(IMPL_ENV, "new").strip().lower() or "new"
    if value not in VALID_IMPLS:
        raise pytest.UsageError(
            f"{IMPL_ENV}={value!r} is not one of {', '.join(VALID_IMPLS)}"
        )
    return value


def fixture_material_text(material_id: str) -> str:
    """Synthetic fixture material as plain text, one paragraph per passage."""
    data = json.loads((FIXTURE_MATERIALS / f"{material_id}.v1.json").read_text("utf-8"))
    return "\n\n".join(passage["text"] for passage in data["passages"])


def fixture_passage_texts(material_id: str) -> list[str]:
    data = json.loads((FIXTURE_MATERIALS / f"{material_id}.v1.json").read_text("utf-8"))
    return [passage["text"] for passage in data["passages"]]


@dataclass
class Harness:
    """Legacy_System adapter (removed in task 3.3). One instance per test and temp database."""

    tmp_path: Path
    monkeypatch: pytest.MonkeyPatch
    transport_calls: list[dict] = field(default_factory=list)
    transport_reply: str = "Synthetic model reply."

    # -- lifecycle -----------------------------------------------------------

    def __post_init__(self) -> None:
        for name in _CONFIG_ENV:
            self.monkeypatch.delenv(name, raising=False)
        self.monkeypatch.setenv("PSYCHTOOL_DB_PATH", str(self.db_path))

    @property
    def db_path(self) -> Path:
        return self.tmp_path / "psychtool.db"

    def new_client(self):
        """A client over a freshly built app on the same database (a restart)."""
        from fastapi.testclient import TestClient

        from psychtool.server.app import create_app

        app = create_app()
        return TestClient(
            app,
            base_url="http://127.0.0.1",
            headers={"X-Psychtool-Token": app.state.session_token},
        )

    # -- model egress configuration -----------------------------------------

    def configure_egress(self, tier: str = "synthetic") -> None:
        """Point the server at a local endpoint and a recording transport.

        No socket is opened: the http transport is replaced by a recorder.
        """
        import psychtool.server.app as app_module

        self.monkeypatch.setenv("PSYCHTOOL_BASE_URL", LOCAL_BASE_URL)
        self.monkeypatch.setenv("PSYCHTOOL_MODEL", "local-model")
        self.monkeypatch.setenv("PSYCHTOOL_DATA_TIER", tier)
        self.monkeypatch.setenv("PSYCHTOOL_API_KEY", "synthetic-test-key")
        self.monkeypatch.setenv("PSYCHTOOL_TRANSPORT", "http")

        def recording_transport(config, envelope):
            self.transport_calls.append(envelope)
            return self.transport_reply

        self.monkeypatch.setattr(app_module, "http_transport", recording_transport)

    # -- legacy-only helpers -------------------------------------------------

    def mark_claim_verified(self, case_id: str, claim_id: str) -> None:
        """Seed a verified claim; the legacy API has no verify route."""
        from psychtool.store.sqlite_store import SqliteStore

        SqliteStore(self.db_path).case(case_id).mark_claim_status(claim_id, "verified")

    def audit_actions(self, case_id: str) -> list[str]:
        """Audit action names for one case, oldest first (never any text)."""
        raw = sqlite3.connect(self.db_path)
        try:
            rows = raw.execute(
                "SELECT action FROM audit_log WHERE case_id = ? ORDER BY seq",
                (case_id,),
            ).fetchall()
        finally:
            raw.close()
        return [row[0] for row in rows]

    def crash_while_sending(self, case_id: str, request_id: str) -> None:
        """End a child process that holds the send lock, leaving it behind."""
        result = subprocess.run(
            [sys.executable, "-c", _CRASH_CHILD, str(self.db_path), case_id, request_id],
            cwd=REPO_ROOT,
            capture_output=True,
            timeout=120,
        )
        assert result.returncode == 0, "crash child failed before taking the lock"

    def restart_and_recover(self) -> list[dict]:
        """Run startup recovery of stale send locks as a new boot would."""
        from psychtool.store.recovery import BOOT_ID, recover_stale_send_locks
        from psychtool.store.sqlite_store import SqliteStore

        return recover_stale_send_locks(SqliteStore(self.db_path), BOOT_ID)


class _RecordingTransport:
    """Stands in for the model transport: records the envelope, opens no socket."""

    def __init__(self, owner: NewHarness) -> None:
        self._owner = owner

    def send(self, destination: str, content: str) -> str:
        self._owner.transport_calls.append(json.loads(content))
        return self._owner.transport_reply


@dataclass
class NewHarness:
    """New_System adapter: ``psychtool_next.interfaces.server.create_app``.

    Same helper surface as ``Harness``. The legacy-only helpers act on the v2
    store instead of the legacy one. The server reads ``app.state.config`` on
    every request, so ``configure_egress`` after a client exists still applies.
    """

    tmp_path: Path
    monkeypatch: pytest.MonkeyPatch
    transport_calls: list[dict] = field(default_factory=list)
    transport_reply: str = "Synthetic model reply."
    _apps: list = field(default_factory=list)
    _egress: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in _CONFIG_ENV:
            self.monkeypatch.delenv(name, raising=False)
        self.monkeypatch.setenv("PSYCHTOOL_DB_PATH", str(self.db_path))

    @property
    def db_path(self) -> Path:
        return self.tmp_path / "psychtool_next.db"

    def _config(self):
        from psychtool_next.interfaces.server import ServerConfig

        return ServerConfig(db_path=self.db_path, web_dist=None, **self._egress)

    def new_client(self):
        from fastapi.testclient import TestClient

        from psychtool_next.interfaces.server import create_app

        app = create_app(self._config())
        self._apps.append(app)
        return TestClient(
            app,
            base_url="http://127.0.0.1",
            headers={"X-Psychtool-Token": app.state.session_token},
        )

    def configure_egress(self, tier: str = "synthetic") -> None:
        """Local endpoint plus a recording ``http`` transport. ``real`` tier = real profile."""
        self._egress = {
            "profile": "real" if tier == "real" else "fake",
            "transport": "http",
            "base_url": LOCAL_BASE_URL,
            "model": "local-model",
            "api_key": "synthetic-test-key",
            "transports": {"http": _RecordingTransport(self)},
        }
        config = self._config()
        for app in self._apps:
            app.state.config = config

    def _store(self):
        from psychtool_next.adapters.store import CaseStore

        return CaseStore(self.db_path)

    def mark_claim_verified(self, case_id: str, claim_id: str) -> None:
        store = self._store()
        try:
            store.set_claim_status(case_id, claim_id, "verified")
        finally:
            store.close()

    def audit_actions(self, case_id: str) -> list[str]:
        store = self._store()
        try:
            return [row.action for row in store.list_audit(case_id)]
        finally:
            store.close()

    def crash_while_sending(self, case_id: str, request_id: str) -> None:
        """Leave the request in ``sending`` as a crashed server would."""
        from psychtool_next.domain.egress import EgressState

        store = self._store()
        try:
            store.set_staged_state(case_id, request_id, EgressState.SENDING)
        finally:
            store.close()

    def restart_and_recover(self) -> list[dict]:
        from psychtool_next.adapters.store import StagedHistoryRecord
        from psychtool_next.application.egress_flow import EgressFlow

        store = self._store()
        try:
            flow = EgressFlow(store, history=lambda **f: StagedHistoryRecord(**f))
            return [
                {"case_id": r.case_id, "request_id": r.request_id, "prior_status": "approved"}
                for r in flow.recover_interrupted()
            ]
        finally:
            store.close()


def make_harness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Harness:
    """Build the adapter for the selected implementation (default: the New_System)."""
    if select_impl() == "new":
        return NewHarness(tmp_path, monkeypatch)  # type: ignore[return-value]
    return Harness(tmp_path, monkeypatch)


# -- shared request helpers (HTTP shapes are part of the recorded contract) ---

CASE = "case-a"
TEMPLATE = "intake-report"


def create_case(client, case_id: str = CASE):
    return client.post("/api/workspaces", json={"case_id": case_id})


def upload(client, material_id: str, text: str | None = None, *, filename=None,
           data: bytes | None = None, case_id: str = CASE):
    payload = data if data is not None else (text or fixture_material_text(material_id)).encode()
    return client.post(
        f"/api/workspaces/{case_id}/materials",
        data={"material_id": material_id, "title": f"Synthetic {material_id}",
              "provider": "synthetic author", "date": "2026-10-05"},
        files={"file": (filename or f"{material_id}.txt", payload, "application/octet-stream")},
    )


def confirmed_case_with_material(client, material_id: str = "m1", case_id: str = CASE):
    """Create a case, confirm it as synthetic, upload one fixture material."""
    assert create_case(client, case_id).status_code == 201
    assert client.post(f"/api/workspaces/{case_id}/synthetic-confirmation").status_code == 200
    response = upload(client, material_id, case_id=case_id)
    assert response.status_code == 200, response.text
    return response.json()


def accept_first_suggestion(client, material_id: str = "m1", case_id: str = CASE,
                            provider_role: str = "self_report") -> dict:
    suggestions = client.get(
        f"/api/workspaces/{case_id}/materials/{material_id}/suggestions",
        params={"provider_role": provider_role},
    )
    assert suggestions.status_code == 200, suggestions.text
    response = client.post(f"/api/workspaces/{case_id}/claims", json=suggestions.json()[0])
    assert response.status_code == 200, response.text
    return response.json()


def section_body(claim_ids: list[str], text: str = "Synthetic draft text.",
                 status: str = "draft", reviewer: str | None = None) -> dict:
    return {"template_id": TEMPLATE, "template_version": 1, "text": text,
            "claim_ids": claim_ids, "status": status, "reviewer": reviewer}


def prepare_body(claim_ids: list[str], section_id: str = "history") -> dict:
    return {"template_id": TEMPLATE, "template_version": 1, "section_id": section_id,
            "claim_ids": claim_ids, "instructions": "Write the background section.",
            "purpose": "section_generation"}


HarnessFactory = Callable[[Path, pytest.MonkeyPatch], Harness]
