"""Parity: claim review from sentence evidence (Requirement 1.1).

Synthetic data only.
"""

from __future__ import annotations

from tests.parity.harness import (
    CASE,
    TEMPLATE,
    accept_first_suggestion,
    confirmed_case_with_material,
    fixture_passage_texts,
    section_body,
)


def _suggestions(client, material_id="m1", provider_role="self_report"):
    return client.get(
        f"/api/workspaces/{CASE}/materials/{material_id}/suggestions",
        params={"provider_role": provider_role},
    )


def test_suggestions_cite_stored_evidence_and_source_passages(client):
    confirmed_case_with_material(client, "m1")
    response = _suggestions(client)
    assert response.status_code == 200
    items = response.json()
    assert [s["source_passage_id"] for s in items] == ["p001", "p002"]
    texts = fixture_passage_texts("m1")
    for suggestion, passage_text in zip(items, texts):
        assert suggestion["source_document_id"] == "m1"
        assert suggestion["source_version"] == 1
        assert suggestion["provider_role"] == "self_report"
        assert suggestion["source_text"] == passage_text
        assert suggestion["evidence_ids"]


def test_suggestions_with_invalid_role_are_400(client):
    confirmed_case_with_material(client, "m1")
    assert _suggestions(client, provider_role="not-a-role").status_code == 400


def test_accepted_claim_starts_pending_and_is_listed(client):
    confirmed_case_with_material(client, "m1")
    claim = accept_first_suggestion(client)
    assert claim["verification_status"] == "pending"
    assert claim["case_id"] == CASE
    assert claim["version"] == 1
    assert claim["evidence_ids"]
    listed = client.get(f"/api/workspaces/{CASE}/claims").json()
    assert [c["id"] for c in listed] == [claim["id"]]


def test_claim_with_unknown_evidence_is_400_with_fixed_body(client):
    confirmed_case_with_material(client, "m1")
    suggestion = _suggestions(client).json()[0]
    suggestion["evidence_ids"] = ["ev_does_not_exist"]
    response = client.post(f"/api/workspaces/{CASE}/claims", json=suggestion)
    assert response.status_code == 400
    assert response.json() == {"detail": "invalid claim"}
    assert client.get(f"/api/workspaces/{CASE}/claims").json() == []


def test_claim_audit_row_is_written(harness, client):
    confirmed_case_with_material(client, "m1")
    accept_first_suggestion(client)
    assert "claim.accept" in harness.audit_actions(CASE)


def test_evidence_choice_is_saved_and_labeled_as_clinician_set(client):
    confirmed_case_with_material(client, "m1")
    item = client.get(f"/api/workspaces/{CASE}/evidence").json()["items"][0]
    response = client.put(
        f"/api/workspaces/{CASE}/evidence/{item['id']}",
        json={"category": "daily_living", "role": "client"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["category"] == "daily_living"
    assert body["category_set_by"] == "clinician"
    assert body["role"] == "client"
    assert body["role_set_by"] == "clinician"
    assert body["invalidation"] == {
        "claims": [],
        "sections": [],
        "egress": [],
        "toast": (
            "Your change was saved. 0 sections were returned to Needs review. "
            "Unsaved text was not changed."
        ),
    }


def test_invalid_evidence_choices_are_400_and_unknown_id_is_rejected(client):
    confirmed_case_with_material(client, "m1")
    item = client.get(f"/api/workspaces/{CASE}/evidence").json()["items"][0]
    path = f"/api/workspaces/{CASE}/evidence/{item['id']}"
    assert client.put(path, json={}).status_code == 400
    assert client.put(path, json={"category": "bogus"}).status_code == 400
    assert client.put(path, json={"role": "bogus"}).status_code == 400
    assert client.put(
        f"/api/workspaces/{CASE}/evidence/ev_missing", json={"category": "other"}
    ).status_code in {400, 404}


def test_changing_category_returns_verified_claim_to_pending_and_approved_section_to_review(
    harness, client
):
    """R6 correction cascade (ADR 0018), recorded at the HTTP boundary."""
    confirmed_case_with_material(client, "m1")
    claim = accept_first_suggestion(client)
    harness.mark_claim_verified(CASE, claim["id"])
    saved = client.put(
        f"/api/workspaces/{CASE}/sections/history",
        json=section_body([claim["id"]], status="approved", reviewer="synthetic reviewer"),
    )
    assert saved.status_code == 200
    assert saved.json()["status"] == "approved"

    evidence_id = claim["evidence_ids"][0]
    response = client.put(
        f"/api/workspaces/{CASE}/evidence/{evidence_id}",
        json={"category": "behavioral_observations"},
    )
    assert response.status_code == 200

    claims = client.get(f"/api/workspaces/{CASE}/claims").json()
    assert next(c for c in claims if c["id"] == claim["id"])["verification_status"] == "pending"
    states = client.get(
        f"/api/workspaces/{CASE}/sections", params={"template_id": TEMPLATE}
    ).json()
    history = next(s for s in states if s["section_id"] == "history")
    assert history["status"] == "needs_review"
