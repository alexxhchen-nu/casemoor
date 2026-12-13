"""Adapter for the Parity_Suite.

The parity tests talk to the implementation only through ``Harness``. It wraps
``psychtool_next.interfaces.server.create_app`` (served in process through
``TestClient``) and a few helpers for seeding and crash simulation. The suite
first ran against the removed legacy implementation and recorded this contract;
the legacy adapter and the ``PSYCHTOOL_IMPL`` switch were removed with it
(casemoor-rename task 3.3).

Only synthetic data is used. Fixture text comes from
``fixtures/case_a001/materials`` (synthetic participant A and related notes).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_MATERIALS = REPO_ROOT / "fixtures" / "case_a001" / "materials"

# Environment variables read by the config loaders. Cleared before each test so a
# developer's shell cannot change what is recorded.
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

def fixture_material_text(material_id: str) -> str:
    """Synthetic fixture material as plain text, one paragraph per passage."""
    data = json.loads((FIXTURE_MATERIALS / f"{material_id}.v1.json").read_text("utf-8"))
    return "\n\n".join(passage["text"] for passage in data["passages"])


def fixture_passage_texts(material_id: str) -> list[str]:
    data = json.loads((FIXTURE_MATERIALS / f"{material_id}.v1.json").read_text("utf-8"))
    return [passage["text"] for passage in data["passages"]]


class _RecordingTransport:
    """Stands in for the model transport: records the envelope, opens no socket."""

    def __init__(self, owner: Harness) -> None:
        self._owner = owner

    def send(self, destination: str, content: str) -> str:
        self._owner.transport_calls.append(json.loads(content))
        return self._owner.transport_reply


@dataclass
class Harness:
    """One instance per test and temporary database, over ``psychtool_next``.

    The server reads ``app.state.config`` on every request, so
    ``configure_egress`` after a client exists still applies.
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
