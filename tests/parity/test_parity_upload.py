"""Parity: material upload and paste (Requirement 1.1). Synthetic data only."""

from __future__ import annotations

import json

import pytest

from tests.parity.harness import (
    CASE,
    confirmed_case_with_material,
    create_case,
    fixture_passage_texts,
    upload,
)

MARKER = "ZEBRA-PARITY-MARKER-4f1c"


def test_upload_is_refused_until_case_is_confirmed(harness, client):
    create_case(client)
    response = upload(client, "m1")
    assert response.status_code == 409
    assert response.json()["reason"] == "confirmation_required"
    assert client.get(f"/api/workspaces/{CASE}/materials").json() == []


def test_confirmed_upload_stores_passages_per_paragraph(client):
    body = confirmed_case_with_material(client, "m1")
    assert body["requires_human_review"] is True
    assert body["blocked_paragraphs"] == 0
    material = body["material"]
    assert material["id"] == "m1"
    assert material["version"] == 1
    assert [p["text"] for p in material["passages"]] == fixture_passage_texts("m1")
    assert [p["id"] for p in material["passages"]] == ["p001", "p002"]

    listed = client.get(f"/api/workspaces/{CASE}/materials").json()
    assert [m["id"] for m in listed] == ["m1"]


def test_upload_creates_persisted_evidence(client):
    confirmed_case_with_material(client, "m1")
    evidence = client.get(f"/api/workspaces/{CASE}/evidence").json()
    assert evidence["needs_extraction"] is False
    quotes = [item["quote"] for item in evidence["items"]]
    assert quotes
    source_text = " ".join(fixture_passage_texts("m1"))
    assert all(quote in source_text for quote in quotes)


def test_reupload_of_same_material_id_makes_a_new_version(client):
    confirmed_case_with_material(client, "m1")
    response = upload(client, "m1", "Synthetic revised paragraph.")
    assert response.status_code == 200
    assert response.json()["material"]["version"] == 2


@pytest.mark.parametrize(
    ("filename", "data", "status", "reason"),
    [
        ("scan.pdf", b"%PDF-1.4 synthetic", 400, "scan_not_supported"),
        ("scan.png", b"\x89PNG synthetic", 400, "scan_not_supported"),
        ("notes.docx", b"synthetic", 400, "unsupported_type"),
        ("bad.txt", b"\xff\xfe\x00bad", 400, "not_utf8"),
        ("empty.txt", b"", 400, "empty"),
    ],
)
def test_rejected_upload_has_type_only_reason_and_writes_nothing(
    client, filename, data, status, reason
):
    confirmed_case_with_material(client, "m1")
    before = client.get(f"/api/workspaces/{CASE}/materials").json()
    response = upload(client, "m2", filename=filename, data=data)
    assert response.status_code == status
    assert response.json()["reason"] == reason
    assert client.get(f"/api/workspaces/{CASE}/materials").json() == before


def test_oversized_upload_is_413(client):
    confirmed_case_with_material(client, "m1")
    response = upload(client, "m2", data=b"a" * (10 * 1024 * 1024 + 1))
    assert response.status_code == 413
    assert response.json()["reason"] == "too_large"


def test_rejection_body_does_not_echo_file_content(client):
    confirmed_case_with_material(client, "m1")
    response = upload(client, "m2", filename="notes.docx", data=MARKER.encode())
    assert response.status_code == 400
    assert MARKER not in json.dumps(response.json())


def test_paste_requires_synthetic_confirmation_flag(client):
    create_case(client)
    response = client.post(
        f"/api/workspaces/{CASE}/materials/paste",
        json={"material_id": "p1", "title": "Pasted", "provider": "synthetic author",
              "date": "2026-10-05", "text": "Synthetic pasted paragraph.",
              "synthetic_confirmed": False},
    )
    assert response.status_code == 400


def test_confirmed_paste_imports_and_records_case_confirmation(client):
    create_case(client)
    response = client.post(
        f"/api/workspaces/{CASE}/materials/paste",
        json={"material_id": "p1", "title": "Pasted", "provider": "synthetic author",
              "date": "2026-10-05", "text": "Synthetic pasted paragraph.",
              "synthetic_confirmed": True},
    )
    assert response.status_code == 200
    assert response.json()["material"]["passages"][0]["text"] == "Synthetic pasted paragraph."
    assert client.get(f"/api/workspaces/{CASE}").json()["synthetic_confirmed"] is True


def test_identifier_findings_report_categories_not_values(client):
    create_case(client)
    response = client.post(
        f"/api/workspaces/{CASE}/materials/paste",
        json={"material_id": "p1", "title": "Pasted", "provider": "synthetic author",
              "date": "2026-10-05", "text": "Synthetic note. Call 312-555-0142.",
              "synthetic_confirmed": True},
    )
    assert response.status_code == 200
    findings = response.json()["identifier_findings"]
    assert findings == [{"category": "telephone", "label": "Telephone numbers"}]
    assert "312-555-0142" not in json.dumps(findings)
