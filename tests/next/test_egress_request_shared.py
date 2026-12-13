"""The CLI and the server build the same egress request (cutover prerequisite).

Both paths call ``application.egress_request.build_prepare_input``. For the same
case, claims, instructions and settings they must store byte-identical content,
destination, source versions and hash, and the preview must never contain a seeded
synthetic identifier. Synthetic data only; no socket is opened.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from psychtool_next.adapters.store import CaseStore
from psychtool_next.interfaces.cli import egress_flow as cli_flow
from psychtool_next.interfaces.cli.settings import Settings
from psychtool_next.interfaces.server import ServerConfig, create_app

LOCAL = "http://127.0.0.1:11434/v1"
CASE = "case-a"
PHONE = "312-555-0142"
NAME = "Mira Quenby"
TOKEN = "t" * 40
INSTRUCTIONS = "Write the background section."


class _Null:
    def send(self, destination: str, content: str) -> str:  # pragma: no cover
        raise AssertionError("nothing is sent in these tests")


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "next.db"


@pytest.fixture
def client(db: Path) -> TestClient:
    config = ServerConfig(
        db_path=db,
        profile="real",
        transport="http",
        base_url=LOCAL,
        model="local-model",
        session_token=TOKEN,
        web_dist=None,
        transports={"http": _Null()},
    )
    return TestClient(
        create_app(config),
        base_url="http://127.0.0.1",
        headers={"X-Psychtool-Token": TOKEN},
    )


def _settings(db: Path) -> Settings:
    return Settings("real", "http", LOCAL, db, "local-model")


def _seed_claim(client: TestClient, db: Path) -> str:
    assert client.post("/api/workspaces", json={"case_id": CASE}).status_code == 201
    response = client.post(
        f"/api/workspaces/{CASE}/materials/paste",
        json={
            "material_id": "m1",
            "title": "Synthetic note",
            "provider": "synthetic author",
            "date": "2026-10-05",
            "synthetic_confirmed": True,
            "text": f"{NAME} reported poor sleep. Call {PHONE} after school.",
        },
    )
    assert response.status_code == 200, response.text
    with CaseStore(db) as store:
        store.set_known_names(CASE, [NAME])
    suggestions = client.get(
        f"/api/workspaces/{CASE}/materials/m1/suggestions",
        params={"provider_role": "self_report"},
    ).json()
    suggestion = next(s for s in suggestions if PHONE in s["text"] or NAME in s["text"])
    response = client.post(f"/api/workspaces/{CASE}/claims", json=suggestion)
    assert response.status_code == 200, response.text
    claim_id: str = response.json()["id"]
    with CaseStore(db) as store:
        claim = store.get_claim(CASE, claim_id)
        assert claim is not None
        assert PHONE in claim.text or NAME in claim.text  # the seeded identifier is in the input
    return claim_id


def _server_prepare(client: TestClient, claim_id: str) -> dict[str, Any]:
    response = client.post(
        f"/api/workspaces/{CASE}/egress/prepare",
        json={
            "template_id": "intake-report",
            "template_version": 1,
            "section_id": "history",
            "claim_ids": [claim_id],
            "instructions": INSTRUCTIONS,
            "purpose": "section_generation",
        },
    )
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_cli_and_server_prepare_byte_identical_request(client: TestClient, db: Path) -> None:
    claim_id = _seed_claim(client, db)
    served = _server_prepare(client, claim_id)
    with CaseStore(db) as store:
        cli = cli_flow.prepare_request(
            store, _settings(db), CASE, "cli-1", [claim_id], INSTRUCTIONS
        )
        server = store.get_staged(CASE, served["request_id"])
        assert server is not None
        assert cli.content == server.content
        assert cli.content_hash == server.content_hash == served["content_hash"]
        assert cli.destination == server.destination == LOCAL
        assert cli.source_versions == server.source_versions
        assert [name for name, _ in cli.source_versions] == [claim_id]  # keyed by claim id
    assert served["preview"] in cli.content.replace("\\n", "\n")


def test_cli_preview_never_contains_a_seeded_identifier(client: TestClient, db: Path) -> None:
    claim_id = _seed_claim(client, db)
    with CaseStore(db) as store:
        staged = cli_flow.prepare_request(
            store, _settings(db), CASE, "cli-1", [claim_id], INSTRUCTIONS
        )
        stored = store.get_staged(CASE, "cli-1")
    assert stored is not None
    for text in (staged.content, stored.content):
        assert PHONE not in text
        assert NAME not in text


def test_cli_refuses_protected_source_text_like_the_server(client: TestClient, db: Path) -> None:
    claim_id = _seed_claim(client, db)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE claims SET text = ? WHERE id = ?", ("MMPI-2 item 12 scoring key", claim_id))
    conn.commit()
    conn.close()
    with CaseStore(db) as store:
        with pytest.raises(cli_flow.EgressRefused, match="protected"):
            cli_flow.prepare_request(
                store, _settings(db), CASE, "cli-1", [claim_id], INSTRUCTIONS
            )
        assert store.get_staged(CASE, "cli-1") is None
    response = client.post(
        f"/api/workspaces/{CASE}/egress/prepare",
        json={
            "template_id": "intake-report",
            "template_version": 1,
            "section_id": "history",
            "claim_ids": [claim_id],
            "instructions": INSTRUCTIONS,
            "purpose": "section_generation",
        },
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "protected_content"


def test_get_egress_with_non_json_content_is_a_fixed_409(client: TestClient, db: Path) -> None:
    claim_id = _seed_claim(client, db)
    served = _server_prepare(client, claim_id)
    conn = sqlite3.connect(db)
    conn.execute(
        "UPDATE staged_requests SET content = ? WHERE id = ?",
        ("not json " + NAME, served["request_id"]),
    )
    conn.commit()
    conn.close()
    response = client.get(f"/api/workspaces/{CASE}/egress/{served['request_id']}")
    assert response.status_code == 409
    assert response.json() == {"detail": "egress request state conflict"}
    assert NAME not in response.text
