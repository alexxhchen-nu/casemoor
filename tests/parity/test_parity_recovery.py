"""Parity: fail-closed recovery after a crash during send (Requirement 1.1).

A child process takes the production send lock and ends without releasing
it. A restart then recovers the lock. Synthetic data only.
"""

from __future__ import annotations

from tests.parity.harness import CASE, accept_first_suggestion, create_case, prepare_body


def _approved_request(harness, client) -> dict:
    harness.configure_egress("real")
    create_case(client)
    pasted = client.post(
        f"/api/workspaces/{CASE}/materials/paste",
        json={"material_id": "m1", "title": "Synthetic note", "provider": "synthetic author",
              "date": "2026-10-05", "synthetic_confirmed": True,
              "text": "Synthetic participant A reported poor sleep."},
    )
    assert pasted.status_code == 200
    claim = accept_first_suggestion(client)
    prepared = client.post(
        f"/api/workspaces/{CASE}/egress/prepare", json=prepare_body([claim["id"]])
    ).json()
    approved = client.post(
        f"/api/workspaces/{CASE}/egress/{prepared['request_id']}/approve",
        json={"content_hash": prepared["content_hash"], "reviewer": "synthetic reviewer"},
    )
    assert approved.status_code == 200
    return prepared


def test_crash_mid_send_marks_request_send_interrupted_and_blocks_resend(harness, client):
    prepared = _approved_request(harness, client)
    request_id = prepared["request_id"]
    path = f"/api/workspaces/{CASE}/egress/{request_id}"

    harness.crash_while_sending(CASE, request_id)
    recovered = harness.restart_and_recover()

    assert len(recovered) == 1
    assert recovered[0]["request_id"] == request_id
    assert recovered[0]["prior_status"] == "approved"

    restarted = harness.new_client()
    assert restarted.get(path).json()["status"] == "send_interrupted"
    assert restarted.post(f"{path}/send").status_code == 409
    assert harness.transport_calls == []
    assert harness.audit_actions(CASE).count("egress.send_lock_recovered") == 1


def test_recovery_is_idempotent(harness, client):
    prepared = _approved_request(harness, client)
    harness.crash_while_sending(CASE, prepared["request_id"])
    assert len(harness.restart_and_recover()) == 1
    assert harness.restart_and_recover() == []
    assert harness.audit_actions(CASE).count("egress.send_lock_recovered") == 1


def test_recovery_without_stale_locks_changes_nothing(harness, client):
    prepared = _approved_request(harness, client)
    path = f"/api/workspaces/{CASE}/egress/{prepared['request_id']}"
    assert harness.restart_and_recover() == []
    assert client.get(path).json()["status"] == "approved"
    assert client.post(f"{path}/send").status_code == 200
    assert len(harness.transport_calls) == 1
