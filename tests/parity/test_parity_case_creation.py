"""Parity: case creation (Requirement 1.1). Synthetic data only."""

from __future__ import annotations

import pytest

from tests.parity.harness import CASE, create_case


def test_create_case_returns_201_and_lists_it(client):
    response = create_case(client)
    assert response.status_code == 201
    assert response.json() == {"case_id": CASE}
    assert client.get("/api/workspaces").json() == [{"case_id": CASE}]


def test_new_case_is_not_synthetic_confirmed(client):
    create_case(client)
    assert client.get(f"/api/workspaces/{CASE}").json() == {
        "case_id": CASE,
        "synthetic_confirmed": False,
    }


def test_duplicate_case_is_409_with_fixed_body(client):
    create_case(client)
    response = create_case(client)
    assert response.status_code == 409
    assert response.json() == {"detail": "case already exists"}


@pytest.mark.parametrize("case_id", ["../escape", "", "-leading", "has space", "x" * 65])
def test_malformed_case_id_is_400_and_creates_nothing(client, case_id):
    response = client.post("/api/workspaces", json={"case_id": case_id})
    assert response.status_code == 400
    assert response.json() == {"detail": "invalid request"}
    assert client.get("/api/workspaces").json() == []


def test_unknown_case_is_404(client):
    response = client.get("/api/workspaces/missing-case")
    assert response.status_code == 404
    assert response.json() == {"detail": "case not found"}


def test_synthetic_confirmation_is_idempotent_and_survives_restart(harness, client):
    create_case(client)
    for _ in range(2):
        response = client.post(f"/api/workspaces/{CASE}/synthetic-confirmation")
        assert response.status_code == 200
        assert response.json() == {"case_id": CASE, "synthetic_confirmed": True}
    assert harness.audit_actions(CASE).count("case.confirm_synthetic") == 1

    reopened = harness.new_client()
    assert reopened.get(f"/api/workspaces/{CASE}").json()["synthetic_confirmed"] is True


def test_cases_are_isolated_from_each_other(client):
    create_case(client, "case-a")
    create_case(client, "case-b")
    client.post("/api/workspaces/case-a/synthetic-confirmation")
    assert client.get("/api/workspaces/case-a").json()["synthetic_confirmed"] is True
    assert client.get("/api/workspaces/case-b").json()["synthetic_confirmed"] is False
    assert client.get("/api/workspaces/case-b/materials").json() == []
