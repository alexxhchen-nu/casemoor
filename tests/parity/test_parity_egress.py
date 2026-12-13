"""Parity: staged model egress, prepare -> approve -> send (Requirement 1.1).

No socket is opened: the harness replaces the model transport with a
recorder. Synthetic data only.
"""

from __future__ import annotations

import json

import pytest

from tests.parity.harness import (
    CASE,
    LOCAL_BASE_URL,
    accept_first_suggestion,
    confirmed_case_with_material,
    create_case,
    prepare_body,
    select_impl,
)

PHONE = "312-555-0142"


def _case_with_claim(client, *, text: str | None = None):
    """A case whose only claim cites a paragraph holding a synthetic phone number."""
    create_case(client)
    response = client.post(
        f"/api/workspaces/{CASE}/materials/paste",
        json={"material_id": "m1", "title": "Synthetic note", "provider": "synthetic author",
              "date": "2026-10-05", "synthetic_confirmed": True,
              "text": text or f"Synthetic participant A reported poor sleep. Call {PHONE}."},
    )
    assert response.status_code == 200, response.text
    return accept_first_suggestion(client)


def _prepare(client, claim):
    response = client.post(f"/api/workspaces/{CASE}/egress/prepare", json=prepare_body([claim["id"]]))
    assert response.status_code == 200, response.text
    return response.json()


def _path(prepared):
    return f"/api/workspaces/{CASE}/egress/{prepared['request_id']}"


def _human_approve(client, prepared, reviewer="synthetic reviewer"):
    return client.post(
        f"{_path(prepared)}/approve",
        json={"content_hash": prepared["content_hash"], "reviewer": reviewer},
    )


def test_prepare_returns_exact_preview_and_hash_without_calling_transport(harness, client):
    harness.configure_egress("real")
    claim = _case_with_claim(client)
    prepared = _prepare(client, claim)
    assert prepared["status"] == "prepared"
    assert prepared["content_hash"]
    assert prepared["requires_human_review"] is True
    assert prepared["workspace_id"] == CASE
    assert prepared["purpose"] == "section_generation"
    assert prepared["provider_base_url"] == LOCAL_BASE_URL
    assert prepared["model"] == "local-model"
    assert prepared["source_refs"] == [
        {"kind": "claim", "id": claim["id"], "version": 1, "evidence_ids": claim["evidence_ids"]}
    ]
    assert harness.transport_calls == []


def test_preview_masks_identifiers_and_lists_their_categories(harness, client):
    harness.configure_egress("real")
    prepared = _prepare(client, _case_with_claim(client))
    assert PHONE not in prepared["preview"]
    assert "[[TELEPHONE_" in prepared["preview"]
    assert "telephone" in prepared["identifier_categories"]


def test_send_before_approval_is_409_and_never_reaches_transport(harness, client):
    harness.configure_egress("real")
    prepared = _prepare(client, _case_with_claim(client))
    assert client.post(f"{_path(prepared)}/send").status_code == 409
    assert harness.transport_calls == []


def test_human_approval_then_send_delivers_the_previewed_payload_once(harness, client):
    harness.configure_egress("real")
    harness.transport_reply = "Synthetic model reply."
    prepared = _prepare(client, _case_with_claim(client))

    approved = _human_approve(client, prepared)
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["approval_mode"] == "human"
    assert approved.json()["reviewer"] == "synthetic reviewer"

    sent = client.post(f"{_path(prepared)}/send")
    assert sent.status_code == 200
    assert sent.json() == {
        "request_id": prepared["request_id"],
        "status": "sent",
        "text": "Synthetic model reply.",
    }
    assert harness.transport_calls == [
        {"model": "local-model", "messages": [{"role": "user", "content": prepared["preview"]}]}
    ]

    assert client.post(f"{_path(prepared)}/send").status_code == 409
    assert len(harness.transport_calls) == 1


def test_sent_request_is_persisted_across_restart_and_stays_terminal(harness, client):
    harness.configure_egress("real")
    prepared = _prepare(client, _case_with_claim(client))
    _human_approve(client, prepared)
    client.post(f"{_path(prepared)}/send")

    reopened = harness.new_client()
    persisted = reopened.get(_path(prepared))
    assert persisted.status_code == 200
    assert persisted.json()["status"] == "sent"
    assert persisted.json()["preview"] == prepared["preview"]
    assert reopened.post(f"{_path(prepared)}/send").status_code == 409
    assert len(harness.transport_calls) == 1


def test_wrong_hash_rejects_approval_invalidates_request_and_blocks_send(harness, client):
    harness.configure_egress("real")
    prepared = _prepare(client, _case_with_claim(client))
    response = client.post(
        f"{_path(prepared)}/approve", json={"content_hash": "0" * 64, "reviewer": "synthetic reviewer"}
    )
    assert response.status_code == 400
    assert response.json() == {"detail": "egress approval rejected"}
    assert client.get(_path(prepared)).json()["status"] == "invalidated"
    assert client.post(f"{_path(prepared)}/send").status_code == 409
    assert harness.transport_calls == []


def test_synthetic_tier_allows_auto_approval_with_a_reason(harness, client):
    harness.configure_egress("synthetic")
    prepared = _prepare(client, _case_with_claim(client))
    response = client.post(
        f"{_path(prepared)}/approve",
        json={"content_hash": prepared["content_hash"], "synthetic_auto_reason": "synthetic fixture"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["approval_mode"] == "synthetic_auto"
    assert body["approval_reason"] == "synthetic fixture"
    assert body["reviewer"] is None


def test_real_tier_refuses_auto_approval(harness, client):
    harness.configure_egress("real")
    prepared = _prepare(client, _case_with_claim(client))
    response = client.post(
        f"{_path(prepared)}/approve",
        json={"content_hash": prepared["content_hash"], "synthetic_auto_reason": "not allowed"},
    )
    assert response.status_code == 400
    assert response.json() == {"detail": "egress approval rejected"}


def test_approval_needs_exactly_one_method(harness, client):
    harness.configure_egress("real")
    prepared = _prepare(client, _case_with_claim(client))
    neither = client.post(f"{_path(prepared)}/approve", json={"content_hash": prepared["content_hash"]})
    both = client.post(
        f"{_path(prepared)}/approve",
        json={"content_hash": prepared["content_hash"], "reviewer": "r",
              "synthetic_auto_reason": "x"},
    )
    assert neither.status_code == 400
    assert both.status_code == 400


@pytest.mark.parametrize("section_id", ["clinical_impressions", "recommendations"])
def test_clinician_authored_sections_are_never_prepared(harness, client, section_id):
    harness.configure_egress("real")
    claim = _case_with_claim(client)
    response = client.post(
        f"/api/workspaces/{CASE}/egress/prepare", json=prepare_body([claim["id"]], section_id)
    )
    assert response.status_code == 400
    assert response.json() == {
        "detail": "this section is written by the clinician and is not sent to the model"
    }


def test_prepare_rejects_caller_controlled_routing_fields(harness, client):
    harness.configure_egress("real")
    claim = _case_with_claim(client)
    body = prepare_body([claim["id"]]) | {
        "provider_base_url": "https://attacker.invalid/v1", "model": "attacker-model"
    }
    response = client.post(f"/api/workspaces/{CASE}/egress/prepare", json=body)
    assert response.status_code == 400


def test_error_bodies_do_not_echo_text_or_secrets(harness, client):
    harness.configure_egress("real")
    prepared = _prepare(client, _case_with_claim(client))
    bad = [
        client.post(f"{_path(prepared)}/approve",
                    json={"content_hash": prepared["content_hash"],
                          "synthetic_auto_reason": "secret-reason-marker"}),
        client.post(f"/api/workspaces/{CASE}/egress/prepare",
                    json=prepare_body(["missing"]) | {"redact": PHONE}),
    ]
    for response in bad:
        assert response.status_code == 400
        encoded = json.dumps(response.json())
        for secret in (PHONE, "synthetic-test-key", "secret-reason-marker", prepared["preview"]):
            assert secret not in encoded


# Intentional difference from the legacy system (psychtool-redesign R4.7 / R10.5, tasks 7.1,
# recorded in WORKLOG.md): after a blocked model output the legacy request stayed "sent";
# the New_System records the terminal state "blocked" and refuses resend. This used to be
# a strict xfail on the new implementation; it is now a normal assertion of the new
# behaviour (casemoor-rename task 3.1, R3.2). The legacy adapter cannot pass it, so it is
# skipped there until task 3.3 removes that adapter.
@pytest.mark.skipif(
    select_impl() == "legacy",
    reason="legacy keeps the request in 'sent'; intentional difference, see comment above",
)
def test_model_output_with_identifiers_is_blocked_without_echo(harness, client):
    harness.configure_egress("real")
    harness.transport_reply = "Provider returned person@example.com and 312-555-9999."
    prepared = _prepare(client, _case_with_claim(client))
    _human_approve(client, prepared)
    response = client.post(f"{_path(prepared)}/send")
    assert response.status_code == 422
    assert response.json() == {"detail": "model output blocked"}
    assert client.get(_path(prepared)).json()["status"] == "blocked"
    assert client.post(f"{_path(prepared)}/send").status_code == 409
    assert len(harness.transport_calls) == 1


def test_unknown_request_is_404(harness, client):
    harness.configure_egress("real")
    _case_with_claim(client)
    response = client.get(f"/api/workspaces/{CASE}/egress/unknown-request")
    assert response.status_code == 404
    assert response.json() == {"detail": "egress request not found"}


def test_changing_cited_evidence_invalidates_unsent_requests(harness, client):
    harness.configure_egress("real")
    claim = _case_with_claim(client)
    prepared = _prepare(client, claim)
    _human_approve(client, prepared)

    evidence_id = claim["evidence_ids"][0]
    response = client.put(
        f"/api/workspaces/{CASE}/evidence/{evidence_id}", json={"category": "medical_history"}
    )
    assert response.status_code == 200
    assert prepared["request_id"] in response.json()["invalidation"]["egress"]
    assert client.get(_path(prepared)).json()["status"] == "invalidated"
    assert client.post(f"{_path(prepared)}/send").status_code == 409
    assert harness.transport_calls == []


def test_egress_lifecycle_writes_ordered_audit_rows(harness, client):
    harness.configure_egress("real")
    prepared = _prepare(client, _case_with_claim(client))
    _human_approve(client, prepared)
    client.post(f"{_path(prepared)}/send")
    actions = [a for a in harness.audit_actions(CASE) if a.startswith("egress.")]
    assert actions == ["egress.prepare", "egress.approve", "egress.send"]


def test_confirmed_case_without_claims_cannot_prepare(harness, client):
    harness.configure_egress("real")
    confirmed_case_with_material(client, "m1")
    response = client.post(f"/api/workspaces/{CASE}/egress/prepare", json=prepare_body(["missing"]))
    assert response.status_code == 400
    assert response.json() == {"detail": "invalid egress request"}
