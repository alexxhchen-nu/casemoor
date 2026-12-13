"""Claim status route (task 9.3, additive): mark a claim pending, verified or conflict-viewed."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from psychtool_next.interfaces.server import ServerConfig, create_app

TOKEN = "s" * 40
CASE = "case-a"


def _client(tmp_path: Path) -> TestClient:
    config = ServerConfig(db_path=tmp_path / "next.db", session_token=TOKEN, web_dist=None)
    return TestClient(
        create_app(config), base_url="http://127.0.0.1", headers={"X-Psychtool-Token": TOKEN}
    )


def _claim_id(client: TestClient) -> str:
    assert client.post("/api/workspaces", json={"case_id": CASE}).status_code == 201
    pasted = client.post(
        f"/api/workspaces/{CASE}/materials/paste",
        json={
            "material_id": "m1",
            "title": "Synthetic note",
            "provider": "synthetic author",
            "date": "2026-10-05",
            "synthetic_confirmed": True,
            "text": "Synthetic participant A reported poor sleep.",
        },
    )
    assert pasted.status_code == 200
    suggestion = client.get(
        f"/api/workspaces/{CASE}/materials/m1/suggestions", params={"provider_role": "self_report"}
    ).json()[0]
    accepted = client.post(f"/api/workspaces/{CASE}/claims", json=suggestion)
    assert accepted.status_code == 200
    return str(accepted.json()["id"])


def test_status_can_be_marked_and_is_returned(tmp_path: Path) -> None:
    client = _client(tmp_path)
    claim_id = _claim_id(client)
    path = f"/api/workspaces/{CASE}/claims/{claim_id}/status"
    response = client.put(path, json={"status": "verified"})
    assert response.status_code == 200
    assert response.json()["verification_status"] == "verified"
    listed = client.get(f"/api/workspaces/{CASE}/claims").json()
    assert [c["verification_status"] for c in listed] == ["verified"]


def test_unknown_status_and_unknown_claim_are_refused(tmp_path: Path) -> None:
    client = _client(tmp_path)
    claim_id = _claim_id(client)
    bad = client.put(f"/api/workspaces/{CASE}/claims/{claim_id}/status", json={"status": "done"})
    assert bad.status_code == 400
    missing = client.put(f"/api/workspaces/{CASE}/claims/nope/status", json={"status": "verified"})
    assert missing.status_code == 404
    assert missing.json() == {"detail": "claim not found"}
