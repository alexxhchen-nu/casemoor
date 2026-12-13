"""``material add`` and ``claims add`` in the rebuilt CLI (task 7.4; R10.6, R4.1)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from psychtool_next.adapters.screening import LocalIdentifierProcessor, ProtectedContentScreen
from psychtool_next.adapters.store import CaseStore
from psychtool_next.adapters.store_uploads import StoreUploads
from psychtool_next.application.claims import CLAIM_MESSAGES
from psychtool_next.application.ingest_upload import (
    MAX_UPLOAD_BYTES,
    UPLOAD_MESSAGES,
    IdentifierOutcome,
    ProcessedMaterial,
)
from psychtool_next.interfaces.cli import ingest
from psychtool_next.interfaces.cli.app import app
from psychtool_next.interfaces.server import ServerConfig, create_app
from psychtool_next.interfaces.server import services as server_services
from typer.testing import CliRunner

runner = CliRunner()
CASE = "case-a"
OTHER = "case-b"
TOKEN = "s" * 40
TEXT = "Synthetic participant A reported poor sleep."
MARKER = "ZQXLEAKMARKER"

_ENV = ("PSYCHTOOL_PROFILE", "PSYCHTOOL_TRANSPORT", "PSYCHTOOL_BASE_URL", "NO_COLOR")


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in _ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PSYCHTOOL_DB_PATH", str(tmp_path / "cli.db"))


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "cli.db"


def _case(db: Path, case_id: str = CASE, *, confirmed: bool = True) -> None:
    with CaseStore(db) as store:
        store.create_case(
            case_id,
            case_id,
            synthetic_confirmed_at="2026-01-01T00:00:00+00:00" if confirmed else None,
        )


def _file(tmp_path: Path, text: str | bytes = TEXT, name: str = "note.txt") -> Path:
    path = tmp_path / name
    path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return path


def _add_material(case_id: str, path: Path, *extra: str, material_id: str = "m1") -> Any:
    return runner.invoke(
        app,
        [
            "material",
            "add",
            case_id,
            str(path),
            "--material-id",
            material_id,
            "--title",
            "Synthetic note",
            "--provider",
            "synthetic author",
            "--date",
            "2026-10-05",
            *extra,
        ],
    )


def _evidence_ids(db: Path, case_id: str = CASE) -> list[str]:
    with CaseStore(db) as store:
        return [e.id for e in store.list_evidence(case_id) if e.status == "active"]


def _add_claim(case_id: str, evidence: Sequence[str], *extra: str) -> Any:
    args = ["claims", "add", case_id, "--material", "m1", "--passage", "p001"]
    for item in evidence:
        args += ["--evidence", item]
    args += ["--role", "self_report", "--setting", "intake", *extra]
    return runner.invoke(app, args)


# --- material add: happy paths ----------------------------------------------------


def test_material_add_stores_original_text_and_extracts_evidence(tmp_path: Path, db: Path) -> None:
    _case(db)
    result = _add_material(CASE, _file(tmp_path))
    assert result.exit_code == 0, result.stdout
    assert "added material m1 v1" in result.stdout
    assert "requires human review" in result.stdout
    assert TEXT not in result.stdout
    with CaseStore(db) as store:
        assert [p.text for p in store.list_paragraphs(CASE, "m1")] == [TEXT]
        assert any(
            a.action == "material.import" and a.actor == "cli" for a in store.list_audit(CASE)
        )
    assert _evidence_ids(db)


def test_material_add_json_output_and_markdown_file(tmp_path: Path, db: Path) -> None:
    _case(db)
    result = _add_material(CASE, _file(tmp_path, f"# Notes\n\n{TEXT}", "n.md"), "--json")
    assert result.exit_code == 0
    body = json.loads(result.stdout)
    assert body["material_id"] == "m1"
    assert body["version"] == 1
    assert body["passage_count"] == 2
    assert body["blocked_paragraphs"] == 0
    assert body["requires_human_review"] is True
    assert body["evidence_count"] >= 1


def test_partly_protected_upload_holds_back_only_those_paragraphs(tmp_path: Path, db: Path) -> None:
    _case(db)
    held = f"The scoring rules and norms {MARKER} are listed here."
    result = _add_material(CASE, _file(tmp_path, f"{TEXT}\n\n{held}"), "--json")
    assert result.exit_code == 0
    assert json.loads(result.stdout)["blocked_paragraphs"] == 1
    assert MARKER not in result.stdout
    with CaseStore(db) as store:
        assert [p.text for p in store.list_paragraphs(CASE, "m1")] == [TEXT]


# --- material add: rejections never leak content ----------------------------------


def _assert_rejected(result: Any, reason: str, db: Path, *leaks: str) -> None:
    assert result.exit_code == 1
    assert result.stderr.strip() == f"Error: {UPLOAD_MESSAGES[reason]}"
    for leak in leaks:
        assert leak not in result.stdout
        assert leak not in result.stderr
    with CaseStore(db) as store:
        assert store.list_materials(CASE) == []


def test_unconfirmed_case_is_refused_before_anything_is_stored(tmp_path: Path, db: Path) -> None:
    _case(db, confirmed=False)
    path = _file(tmp_path, f"{MARKER} {TEXT}", f"{MARKER}.txt")
    result = _add_material(CASE, path)
    _assert_rejected(result, "confirmation_required", db, MARKER)


@pytest.mark.parametrize(
    ("name", "data", "reason"),
    [
        (f"{MARKER}.pdf", b"%PDF-1.4 " + MARKER.encode(), "scan_not_supported"),
        (f"{MARKER}.docx", MARKER.encode(), "unsupported_type"),
        (f"{MARKER}.txt", b"\xff\xfe" + MARKER.encode(), "not_utf8"),
        (f"{MARKER}.txt", b"  \n\n ", "empty"),
        (f"{MARKER}.txt", b"x" * (MAX_UPLOAD_BYTES + 1), "too_large"),
        (f"{MARKER}.md", f"The norm tables {MARKER} apply.".encode(), "protected_content"),
    ],
)
def test_rejections_use_fixed_type_only_messages(
    tmp_path: Path, db: Path, name: str, data: bytes, reason: str
) -> None:
    _case(db)
    result = _add_material(CASE, _file(tmp_path, data, name))
    _assert_rejected(result, reason, db, MARKER, str(tmp_path))


def test_missing_file_and_missing_case_use_fixed_messages(tmp_path: Path, db: Path) -> None:
    _case(db)
    gone = _add_material(CASE, tmp_path / f"{MARKER}.txt")
    assert gone.exit_code == 1
    assert gone.stderr.strip() == f"Error: {ingest.READ_FAILED}"
    assert MARKER not in gone.stderr
    no_case = _add_material("nope", _file(tmp_path))
    assert no_case.exit_code == 1
    assert no_case.stderr.strip() == f"Error: {ingest.CASE_MISSING}"


def test_json_mode_reports_rejection_as_json(tmp_path: Path, db: Path) -> None:
    _case(db, confirmed=False)
    result = _add_material(CASE, _file(tmp_path), "--json")
    assert result.exit_code == 1
    assert json.loads(result.stdout) == {
        "error": {
            "reason": "confirmation_required",
            "message": UPLOAD_MESSAGES["confirmation_required"],
        }
    }


# --- call order -------------------------------------------------------------------


def test_screen_runs_before_identifiers_and_persist(
    tmp_path: Path, db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _case(db)
    events: list[str] = []

    class Screen(ProtectedContentScreen):
        def blocked_indexes(self, texts: Sequence[str]) -> Sequence[int]:
            events.append("screen")
            return super().blocked_indexes(texts)

    class Identifiers(LocalIdentifierProcessor):
        def process(self, texts: Sequence[str]) -> IdentifierOutcome:
            events.append("identifiers")
            return super().process(texts)

    class Uploads(StoreUploads):
        def persist_material(self, case_id: str, material: ProcessedMaterial) -> int:
            events.append("persist")
            return super().persist_material(case_id, material)

    monkeypatch.setattr(ingest, "ProtectedContentScreen", Screen)
    monkeypatch.setattr(ingest, "LocalIdentifierProcessor", Identifiers)
    monkeypatch.setattr(ingest, "StoreUploads", Uploads)
    assert _add_material(CASE, _file(tmp_path)).exit_code == 0
    assert events == ["screen", "identifiers", "persist"]


def test_nothing_is_persisted_when_identifier_processing_fails(
    tmp_path: Path, db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _case(db)

    class Broken(LocalIdentifierProcessor):
        def process(self, texts: Sequence[str]) -> IdentifierOutcome:
            raise RuntimeError(f"boom {MARKER}")

    monkeypatch.setattr(ingest, "LocalIdentifierProcessor", Broken)
    result = _add_material(CASE, _file(tmp_path))
    _assert_rejected(result, "identifier_check_failed", db, MARKER)


# --- claims add -------------------------------------------------------------------


def _material_with_evidence(tmp_path: Path, db: Path, case_id: str = CASE) -> list[str]:
    _case(db, case_id)
    assert _add_material(case_id, _file(tmp_path)).exit_code == 0
    return _evidence_ids(db, case_id)


def test_claims_add_stores_pending_claim_with_evidence(tmp_path: Path, db: Path) -> None:
    evidence = _material_with_evidence(tmp_path, db)
    result = _add_claim(CASE, evidence)
    assert result.exit_code == 0, result.stderr
    assert result.stdout.strip() == "added claim m1-v1-p001 (pending)"
    with CaseStore(db) as store:
        claim = store.get_claim(CASE, "m1-v1-p001")
        assert claim is not None
        assert (claim.status, claim.text, list(claim.evidence_ids)) == (
            "pending",
            TEXT,
            sorted(evidence),
        )
        assert any(a.action == "claim.accept" and a.actor == "cli" for a in store.list_audit(CASE))


def test_claims_add_json_output(tmp_path: Path, db: Path) -> None:
    evidence = _material_with_evidence(tmp_path, db)
    result = _add_claim(CASE, evidence, "--json")
    assert result.exit_code == 0
    body = json.loads(result.stdout)
    assert body["id"] == "m1-v1-p001"
    assert body["status"] == "pending"
    assert sorted(body["evidence_ids"]) == sorted(evidence)


def test_claims_add_refuses_evidence_id_from_another_case(tmp_path: Path, db: Path) -> None:
    _material_with_evidence(tmp_path, db)
    other = _material_with_evidence(tmp_path, db, OTHER)
    assert other
    result = _add_claim(CASE, other)
    assert result.exit_code == 1
    assert result.stderr.strip() == f"Error: {claim_message('invalid_evidence_ids')}"
    with CaseStore(db) as store:
        assert store.list_claims(CASE) == []
        assert store.list_claims(OTHER) == []


def test_claims_add_refuses_unknown_evidence_unknown_role_and_duplicates(
    tmp_path: Path, db: Path
) -> None:
    evidence = _material_with_evidence(tmp_path, db)
    unknown = _add_claim(CASE, ["ev_000000000000000000000000"])
    assert unknown.exit_code == 1
    assert _add_claim(CASE, evidence).exit_code == 0
    again = _add_claim(CASE, evidence)
    assert again.exit_code == 1
    assert again.stderr.strip() == f"Error: {claim_message('claim_exists')}"
    bad_role = runner.invoke(
        app,
        ["claims", "add", CASE, "--material", "m1", "--passage", "p001"]
        + [x for e in evidence for x in ("--evidence", e)]
        + ["--role", f"{MARKER}", "--setting", "intake"],
    )
    assert bad_role.exit_code == 1
    assert MARKER not in bad_role.stdout + bad_role.stderr


def claim_message(reason: str) -> str:
    return CLAIM_MESSAGES[reason]


# --- same result through the CLI and the server -----------------------------------


def _server(tmp_path: Path) -> TestClient:
    config = ServerConfig(db_path=tmp_path / "server.db", session_token=TOKEN, web_dist=None)
    return TestClient(
        create_app(config), base_url="http://127.0.0.1", headers={"X-Psychtool-Token": TOKEN}
    )


def _server_with_material(tmp_path: Path) -> TestClient:
    client = _server(tmp_path)
    assert client.post("/api/workspaces", json={"case_id": CASE}).status_code == 201
    pasted = client.post(
        f"/api/workspaces/{CASE}/materials/paste",
        json={
            "material_id": "m1",
            "title": "Synthetic note",
            "provider": "synthetic author",
            "date": "2026-10-05",
            "synthetic_confirmed": True,
            "text": TEXT,
        },
    )
    assert pasted.status_code == 200
    return client


def test_cli_and_server_store_the_same_material_evidence_and_claim(
    tmp_path: Path, db: Path
) -> None:
    client = _server_with_material(tmp_path)
    server_material = client.get(f"/api/workspaces/{CASE}/materials").json()
    server_evidence = client.get(f"/api/workspaces/{CASE}/evidence").json()["items"]
    suggestion = client.get(
        f"/api/workspaces/{CASE}/materials/m1/suggestions", params={"provider_role": "self_report"}
    ).json()[0]
    server_claim = client.post(f"/api/workspaces/{CASE}/claims", json=suggestion).json()

    evidence = _material_with_evidence(tmp_path, db)
    assert _add_claim(CASE, evidence).exit_code == 0
    with CaseStore(db) as store:
        cli_material = [
            server_services.material_view(store, CASE, m) for m in store.list_materials(CASE)
        ]
        cli_evidence = server_services.evidence_items(store, CASE)
        claim_record = store.get_claim(CASE, "m1-v1-p001")
        assert claim_record is not None
        cli_claim = server_services.claim_view(claim_record)
    assert cli_material == server_material
    assert cli_evidence == server_evidence
    assert cli_claim == server_claim


def test_cli_and_server_both_refuse_cross_case_evidence(tmp_path: Path, db: Path) -> None:
    client = _server_with_material(tmp_path)
    assert client.post("/api/workspaces", json={"case_id": OTHER}).status_code == 201
    client.post(
        f"/api/workspaces/{OTHER}/materials/paste",
        json={
            "material_id": "m1",
            "title": "Synthetic note",
            "provider": "synthetic author",
            "date": "2026-10-05",
            "synthetic_confirmed": True,
            "text": TEXT,
        },
    )
    foreign = client.get(f"/api/workspaces/{OTHER}/evidence").json()["items"][0]["id"]
    suggestion = client.get(
        f"/api/workspaces/{CASE}/materials/m1/suggestions", params={"provider_role": "self_report"}
    ).json()[0]
    suggestion["evidence_ids"] = [foreign]
    refused = client.post(f"/api/workspaces/{CASE}/claims", json=suggestion)
    assert refused.status_code == 400
    assert client.get(f"/api/workspaces/{CASE}/claims").json() == []

    _material_with_evidence(tmp_path, db)
    _material_with_evidence(tmp_path, db, OTHER)
    assert _add_claim(CASE, [foreign]).exit_code == 1


def test_cli_and_server_both_refuse_an_unconfirmed_case(tmp_path: Path, db: Path) -> None:
    client = _server(tmp_path)
    assert client.post("/api/workspaces", json={"case_id": CASE}).status_code == 201
    upload = client.post(
        f"/api/workspaces/{CASE}/materials",
        files={"file": ("note.txt", TEXT.encode(), "text/plain")},
        data={"material_id": "m1", "title": "t", "provider": "p", "date": "2026-10-05"},
    )
    assert upload.status_code == 409
    assert upload.json()["reason"] == "confirmation_required"
    _case(db, confirmed=False)
    cli = _add_material(CASE, _file(tmp_path), "--json")
    assert json.loads(cli.stdout)["error"]["reason"] == upload.json()["reason"]
    assert json.loads(cli.stdout)["error"]["message"] == upload.json()["detail"]
