"""Parity: section editing and saving (Requirement 1.1).

Synthetic data only.
"""

from __future__ import annotations

from tests.parity.harness import (
    CASE,
    TEMPLATE,
    accept_first_suggestion,
    confirmed_case_with_material,
    section_body,
)


def _states(client):
    response = client.get(f"/api/workspaces/{CASE}/sections", params={"template_id": TEMPLATE})
    assert response.status_code == 200
    return {s["section_id"]: s for s in response.json()}


def _case_with_claim(client):
    confirmed_case_with_material(client, "m1")
    return accept_first_suggestion(client)


def test_template_sections_start_empty(client):
    confirmed_case_with_material(client, "m1")
    states = _states(client)
    assert list(states)[0] == "header"
    assert {"history", "clinical_impressions", "recommendations"} <= set(states)
    assert all(s["status"] == "empty" and s["version"] == 0 for s in states.values())


def test_saved_section_round_trips_text_claims_and_version(client):
    claim = _case_with_claim(client)
    response = client.put(
        f"/api/workspaces/{CASE}/sections/history",
        json=section_body([claim["id"]], text="Synthetic first draft."),
    )
    assert response.status_code == 200
    saved = response.json()
    assert saved["version"] == 1
    assert saved["status"] == "draft"
    assert saved["text"] == "Synthetic first draft."
    assert saved["claim_ids"] == [claim["id"]]

    history = _states(client)["history"]
    assert history["status"] == "draft"
    assert history["text"] == "Synthetic first draft."
    assert history["claim_ids"] == [claim["id"]]
    assert history["version"] == 1


def test_each_save_creates_a_new_version(client):
    claim = _case_with_claim(client)
    path = f"/api/workspaces/{CASE}/sections/history"
    versions = [
        client.put(path, json=section_body([claim["id"]], text=f"Synthetic draft {n}.")).json()["version"]
        for n in range(3)
    ]
    assert versions == [1, 2, 3]


def test_sentences_are_split_and_unsourced_sentences_are_unverified(client):
    claim = _case_with_claim(client)
    response = client.put(
        f"/api/workspaces/{CASE}/sections/history",
        json=section_body([claim["id"]], text="First synthetic sentence. Second synthetic sentence."),
    )
    sentences = response.json()["sentences"]
    assert [s["ordinal"] for s in sentences] == [1, 2]
    assert [s["state"] for s in sentences] == ["unverified", "unverified"]
    assert all(s["evidence_ids"] == [] for s in sentences)


def test_editing_an_approved_section_does_not_keep_it_approved(client):
    claim = _case_with_claim(client)
    path = f"/api/workspaces/{CASE}/sections/history"
    approved = client.put(
        path,
        json=section_body([claim["id"]], status="approved", reviewer="synthetic reviewer"),
    )
    assert approved.json()["status"] == "approved"

    edited = client.put(path, json=section_body([claim["id"]], text="Synthetic edited text."))
    assert edited.status_code == 200
    assert edited.json()["status"] == "draft"
    assert _states(client)["history"]["status"] == "draft"


def test_unknown_claim_is_400_with_fixed_body(client):
    confirmed_case_with_material(client, "m1")
    response = client.put(
        f"/api/workspaces/{CASE}/sections/history",
        json=section_body(["missing-claim"]),
    )
    assert response.status_code == 400
    assert response.json() == {"detail": "invalid section"}


def test_unknown_template_is_400(client):
    confirmed_case_with_material(client, "m1")
    body = section_body([]) | {"template_id": "no-such-template"}
    assert client.put(f"/api/workspaces/{CASE}/sections/history", json=body).status_code == 400


def test_clinician_authored_sections_carry_the_licensed_clinician_gate(client):
    claim = _case_with_claim(client)
    response = client.put(
        f"/api/workspaces/{CASE}/sections/clinical_impressions",
        json=section_body([claim["id"]], text="Synthetic clinician text."),
    )
    assert response.status_code == 200
    assert response.json()["review_gate"] == "licensed_clinician"
    assert _states(client)["history"]["review_gate"] == "standard"


def test_citecheck_annotates_without_writing(client):
    claim = _case_with_claim(client)
    response = client.post(
        f"/api/workspaces/{CASE}/sections/history/citecheck",
        json={"text": "Synthetic sentence.", "template_id": TEMPLATE, "claim_ids": [claim["id"]]},
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"sentences", "blocked", "detail"}
    assert body["blocked"] is False
    assert _states(client)["history"]["status"] == "empty"


def test_saved_section_survives_restart(harness, client):
    claim = _case_with_claim(client)
    client.put(
        f"/api/workspaces/{CASE}/sections/history",
        json=section_body([claim["id"]], text="Synthetic persisted text."),
    )
    reopened = harness.new_client()
    response = reopened.get(f"/api/workspaces/{CASE}/sections", params={"template_id": TEMPLATE})
    history = next(s for s in response.json() if s["section_id"] == "history")
    assert history["text"] == "Synthetic persisted text."


def test_direct_generation_route_is_gone(client):
    confirmed_case_with_material(client, "m1")
    response = client.post(f"/api/workspaces/{CASE}/sections/history/generate")
    assert response.status_code == 410
