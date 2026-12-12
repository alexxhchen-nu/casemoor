"""Example tests for ``LegacyImporter`` (R5.6). Property tests belong to task 6.8.

The legacy workspaces are built with the legacy code (``psychtool``), which is
allowed in tests. The importer itself never imports it.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import traceback
from datetime import datetime
from pathlib import Path

import pytest
from psychtool.core.claims import add_claim as legacy_add_claim
from psychtool.core.egress import EgressRequest, OutboundEnvelope, SourceRef
from psychtool.core.sections import save_section as legacy_save_section
from psychtool.core.workspace import (
    Passage,
    import_material,
    init_workspace,
)
from psychtool.store.sqlite_store import _SCHEMA_VERSION as LEGACY_SCHEMA_VERSION
from psychtool.store.sqlite_store import SqliteStore
from psychtool_next.adapters.legacy_import import (
    AUDIT_ACTOR,
    ImportReport,
    LegacyImporter,
    LegacyImportError,
)
from psychtool_next.adapters.legacy_import.importer import NOTES
from psychtool_next.adapters.legacy_import.source import LEGACY_SCHEMA_VERSION as READER_VERSION
from psychtool_next.adapters.store import CaseStore
from psychtool_next.domain.egress import EgressState, content_hash

SECRET = "ZEBRA-MARKER-7731"  # noqa: S105 - a marker that must never appear in errors
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
CLAIM_FIELDS = {
    "source_document_id": "m1",
    "source_version": 2,
    "source_passage_id": "p002",
    "provider_role": "other_report",
    "observation_setting": "school",
    "record_time": "2026-01-02",
    "category": "behavioral_observations",
    "topic": "attention",
    "text": "Teacher reports short attention span.",
}


def _request(case_id: str, request_id: str, status: str) -> EgressRequest:
    return EgressRequest(
        request_id=request_id,
        workspace_id=case_id,
        purpose="section_generation",
        data_tier="synthetic",
        provider_base_url="http://127.0.0.1:9/v1",
        envelope=OutboundEnvelope(
            model="m", messages=[{"role": "user", "content": f"payload {SECRET}"}]
        ),
        source_refs=[SourceRef(kind="claim", id="c1", version=1, evidence_ids=["e1"])],
        identifier_categories=["names"],
        content_hash="0" * 64,
        status=status,  # type: ignore[arg-type]
        prepared_at="2026-03-01T10:00:00+00:00",
    )


def _build_legacy_case(store: SqliteStore, case_id: str) -> None:
    store.create_case(case_id)
    cs = store.case(case_id)
    cs.set_known_names(["Test Child"])
    for text in ("Intake note.\n\nSecond block v1.", "Intake note.\n\nSecond block v2.\n\nThird."):
        cs.import_material(
            material_id="m1",
            title="Intake",
            provider="Dr Example",
            date="2026-01-01",
            passages=[Passage(id=f"p{i:03d}", text=t) for i, t in enumerate(text.split("\n\n"), 1)],
        )
    cs.import_material(
        material_id="m2",
        title="Dims",
        provider="Dr Example",
        date="2026-01-01",
        passages=[Passage(id="p001", text="Attention")],
        kind="dims",
    )
    cs.add_claim(claim_id="c1", **CLAIM_FIELDS)
    cs.mark_claim_status("c1", "verified")
    base = {
        "template_id": "intake-report",
        "template_version": 1,
        "review_gate": "standard",
        "reviewer": None,
    }
    cs.save_section(
        **base,
        section_id="background",
        text="Draft one.",
        claim_ids=[],
        status="draft",
        updated_at="2026-02-01T09:00:00+00:00",
    )
    cs.save_section(
        **base,
        section_id="background",
        text="Final background.",
        claim_ids=["c1"],
        status="approved",
        updated_at="2026-02-02T09:00:00+00:00",
    )
    cs.save_section(
        template_id="intake-report",
        template_version=1,
        section_id="recommendations",
        text="My recommendations.",
        claim_ids=[],
        status="needs_review",
        review_gate="licensed_clinician",
        reviewer="Dr Example",
        updated_at="2026-02-03T09:00:00+00:00",
    )
    cs.save_section(
        **base,
        section_id="history",
        text="",
        claim_ids=[],
        status="empty",
        updated_at="2026-02-04T09:00:00+00:00",
    )
    cs.save_egress_request(_request(case_id, "req-1", "invalidated"))
    cs.save_egress_request(_request(case_id, "req-2", "sent"))
    cs.append_audit(
        case_id=case_id,
        action="egress.prepare",
        object_type="egress_request",
        object_id="req-1",
        destination="fake",
        item_count=2,
    )


@pytest.fixture
def legacy_db(tmp_path: Path) -> Path:
    path = tmp_path / "legacy.db"
    store = SqliteStore(path)
    _build_legacy_case(store, "case-a")
    _build_legacy_case(store, "case-b")
    store.append_audit(case_id=None, action="case.create", object_type="case", object_id="case-z")
    store._connect().close()
    return path


def _legacy_audit(path: Path, case_id: str) -> list[tuple[str, str]]:
    conn = sqlite3.connect(path)
    try:
        rows = conn.execute(
            "SELECT action, ts FROM audit_log WHERE case_id = ? ORDER BY seq", (case_id,)
        ).fetchall()
    finally:
        conn.close()
    return [(r[0], r[1]) for r in rows]


def _legacy_count(path: Path, sql: str) -> int:
    conn = sqlite3.connect(path)
    try:
        return int(conn.execute(sql).fetchone()[0])
    finally:
        conn.close()


def _unmapped(report: ImportReport) -> dict[str, int]:
    return {item.field: item.count for item in report.unmapped}


def test_reader_schema_version_matches_legacy_code() -> None:
    assert READER_VERSION == LEGACY_SCHEMA_VERSION


def test_sqlite_import_maps_records(legacy_db: Path, tmp_path: Path) -> None:
    target = tmp_path / "new.sqlite3"
    report = LegacyImporter(target).import_sqlite(legacy_db)

    with CaseStore(target) as store:
        assert [c.id for c in store.list_cases()] == ["case-a", "case-b"]
        assert store.get_case("case-a") is not None
        m1 = store.get_material("case-a", "m1")
        assert m1 is not None
        assert (m1.version, m1.kind) == (2, "case")
        joined = "Intake note.\n\nSecond block v2.\n\nThird."
        assert m1.text_hash == hashlib.sha256(joined.encode()).hexdigest()
        m2 = store.get_material("case-a", "m2")
        assert m2 is not None
        assert m2.kind == "dims"

        claim = store.get_claim("case-a", "c1")
        assert claim is not None
        start = len("Intake note.\n\n")
        assert claim.span == (start, start + len("Second block v2."))
        assert claim.status == "verified"
        assert claim.text == CLAIM_FIELDS["text"]

        sections = {s.id: s for s in store.list_sections("case-a")}
        bg = sections["intake-report.background"]
        assert (bg.key, bg.text, bg.saved, bg.approval) == (
            "background",
            "Final background.",
            True,
            True,
        )
        assert bg.updated_at == datetime.fromisoformat("2026-02-02T09:00:00+00:00").isoformat()
        rec = sections["intake-report.recommendations"]
        assert (rec.saved, rec.approval) == (True, False)
        hist = sections["intake-report.history"]
        assert (hist.saved, hist.approval, hist.text) == (False, False, "")

        staged = {r.id: r for r in store.list_staged("case-a")}
        assert staged["req-1"].state is EgressState.DRAFTED
        assert staged["req-2"].state is EgressState.SENT
        assert staged["req-1"].source_versions == (("claim:c1", 1),)
        assert staged["req-1"].destination == "http://127.0.0.1:9/v1"
        assert staged["req-1"].content_hash == content_hash(staged["req-1"].content)
        assert json.loads(staged["req-1"].content)["model"] == "m"

    assert report.read == {
        "cases": 2,
        "materials": 6,
        "claims": 4,
        "sections": 8,
        "staged_requests": 4,
        "audit_entries": _legacy_count(legacy_db, "SELECT COUNT(*) FROM audit_log"),
    }
    assert report.aborted_reason is None


def test_counts_read_vs_written_are_explained(legacy_db: Path, tmp_path: Path) -> None:
    report = LegacyImporter(tmp_path / "new.sqlite3").import_sqlite(legacy_db)
    unmapped = _unmapped(report)
    assert report.written == {
        "cases": 2,
        "materials": 4,
        "claims": 2,
        "sections": 6,
        "staged_requests": 4,
        "audit_entries": report.read["audit_entries"] - 1,
    }
    # every gap between read and written has a matching unmapped entry
    assert unmapped["materials.superseded_versions"] == report.read["materials"] - 4
    assert unmapped["claims.superseded_versions"] == report.read["claims"] - 2
    assert unmapped["sections.superseded_versions"] == report.read["sections"] - 6
    assert unmapped["audit_entries.unattached"] == 1
    assert report.read["audit_entries"] - report.written["audit_entries"] == 1


def test_unmapped_fields_are_reported_not_dropped(legacy_db: Path, tmp_path: Path) -> None:
    report = LegacyImporter(tmp_path / "new.sqlite3").import_sqlite(legacy_db)
    unmapped = _unmapped(report)
    assert unmapped["cases.known_names"] == 2
    assert unmapped["materials.title"] == 4
    assert unmapped["claims.provider_role"] == 2
    assert unmapped["claims.topic"] == 2
    assert unmapped["sections.reviewer"] == 2
    assert unmapped["sections.review_gate"] == 2
    assert unmapped["sections.claim_ids"] == 2
    assert unmapped["staged_requests.purpose"] == 4
    assert unmapped["staged_requests.status_invalidated"] == 2
    assert unmapped["staged_requests.source_ref_evidence_ids"] == 4
    assert unmapped["staged_requests.identifier_categories"] == 4
    assert unmapped["audit_entries.object_id"] >= 1
    for column in ("destination", "item_count"):
        expected = _legacy_count(
            legacy_db,
            f"SELECT COUNT(*) FROM audit_log WHERE case_id IS NOT NULL AND {column} IS NOT NULL",  # noqa: S608
        )
        assert expected >= 2
        assert unmapped[f"audit_entries.{column}"] == expected
    assert all(item.field in NOTES and item.note for item in report.unmapped)
    assert all(item.count > 0 for item in report.unmapped)


def test_evidence_links_have_no_place_and_are_reported(legacy_db: Path, tmp_path: Path) -> None:
    conn = sqlite3.connect(legacy_db)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(
            "INSERT INTO evidence (case_id, evidence_id, material_id, material_version,"
            " passage_id, start, end, quote, suggested_category, category_reason,"
            " suggested_role, role_reason, status, rules_version)"
            " VALUES ('case-a', 'e1', 'm1', 2, 'p002', 0, 5, 'quote', 'other', 'r',"
            " 'to_confirm', 'r', 'active', 'v1')"
        )
        conn.execute(
            "INSERT INTO claim_evidence (case_id, claim_id, version, evidence_id)"
            " VALUES ('case-a', 'c1', 1, 'e1')"
        )
        conn.commit()
    finally:
        conn.close()
    report = LegacyImporter(tmp_path / "new.sqlite3").import_sqlite(legacy_db)
    unmapped = _unmapped(report)
    assert unmapped["evidence"] == 1
    assert unmapped["claim_evidence_links"] == 1


def test_audit_trail_keeps_names_order_and_timestamps(legacy_db: Path, tmp_path: Path) -> None:
    target = tmp_path / "new.sqlite3"
    LegacyImporter(target).import_sqlite(legacy_db)
    with CaseStore(target) as store:
        for case_id in ("case-a", "case-b"):
            legacy = _legacy_audit(legacy_db, case_id)
            new = store.list_audit(case_id)
            assert [a.action for a in new] == [a for a, _ in legacy]
            assert [datetime.fromisoformat(a.at) for a in new] == [
                datetime.fromisoformat(ts) for _, ts in legacy
            ]
            assert {a.actor for a in new} == {AUDIT_ACTOR}
            assert store.verify_audit_chain(case_id)
        assert len(store.list_audit("case-a")) > 3


def test_import_twice_does_not_duplicate(legacy_db: Path, tmp_path: Path) -> None:
    target = tmp_path / "new.sqlite3"
    importer = LegacyImporter(target)
    first = importer.import_sqlite(legacy_db)
    with CaseStore(target) as store:
        before = {c.id: len(store.list_audit(c.id)) for c in store.list_cases()}
    second = importer.import_sqlite(legacy_db)
    with CaseStore(target) as store:
        after = {c.id: len(store.list_audit(c.id)) for c in store.list_cases()}
        assert len(store.list_materials("case-a")) == 2
    assert before == after
    assert second.written == dict.fromkeys(first.written, 0)
    assert second.read == first.read
    assert second.already_present == ("case-a", "case-b")


def test_conflicting_existing_case_aborts_without_partial_write(
    legacy_db: Path, tmp_path: Path
) -> None:
    target = tmp_path / "new.sqlite3"
    with CaseStore(target) as store:
        store.create_case("case-b", "case-b")  # same id, different content
    with pytest.raises(LegacyImportError) as caught:
        LegacyImporter(target).import_sqlite(legacy_db)
    assert caught.value.reason == "conflict_existing_case"
    assert caught.value.report.written == dict.fromkeys(caught.value.report.written, 0)
    assert caught.value.report.read["cases"] == 2
    assert caught.value.report.aborted_reason == "conflict_existing_case"
    with CaseStore(target) as store:
        assert [c.id for c in store.list_cases()] == ["case-b"]
        assert store.list_audit("case-b") == []


def test_not_synthetic_source_is_refused(legacy_db: Path, tmp_path: Path) -> None:
    conn = sqlite3.connect(legacy_db)
    try:
        conn.execute("UPDATE cases SET data_tier = 'real' WHERE case_id = 'case-b'")
        conn.commit()
    finally:
        conn.close()
    target = tmp_path / "new.sqlite3"
    with pytest.raises(LegacyImportError) as caught:
        LegacyImporter(target).import_sqlite(legacy_db)
    assert caught.value.reason == "source_not_synthetic"
    assert not target.exists()


def test_unsupported_legacy_schema_version_is_refused(legacy_db: Path, tmp_path: Path) -> None:
    conn = sqlite3.connect(legacy_db)
    try:
        conn.execute("PRAGMA user_version = 8")
    finally:
        conn.close()
    with pytest.raises(LegacyImportError) as caught:
        LegacyImporter(tmp_path / "new.sqlite3").import_sqlite(legacy_db)
    assert caught.value.reason == "source_unsupported_version"


def test_legacy_source_is_not_modified(legacy_db: Path, tmp_path: Path) -> None:
    digest = hashlib.sha256(legacy_db.read_bytes()).hexdigest()
    LegacyImporter(tmp_path / "new.sqlite3").import_sqlite(legacy_db)
    assert hashlib.sha256(legacy_db.read_bytes()).hexdigest() == digest


def test_missing_source_aborts_with_fixed_reason(tmp_path: Path) -> None:
    with pytest.raises(LegacyImportError) as caught:
        LegacyImporter(tmp_path / "new.sqlite3").import_sqlite(tmp_path / "missing.db")
    assert caught.value.reason == "source_unreadable"
    assert not (tmp_path / "new.sqlite3").exists()


def _json_workspace(tmp_path: Path) -> Path:
    ws = init_workspace(tmp_path / "ws", case_id="case-j")
    import_material(
        ws,
        material_id="m1",
        title="Intake",
        provider="Dr Example",
        date="2026-01-01",
        text="First block.\n\nSecond block.",
    )
    legacy_add_claim(ws, claim_id="c1", **{**CLAIM_FIELDS, "source_version": 1})
    legacy_save_section(
        ws,
        template_id="intake-report",
        template_version=1,
        section_id="history",
        text="History text.",
        claim_ids=["c1"],
        status="approved",
    )
    return ws


def test_json_workspace_import(tmp_path: Path) -> None:
    ws = _json_workspace(tmp_path)
    target = tmp_path / "new.sqlite3"
    report = LegacyImporter(target).import_json_workspace(ws)
    assert report.source_kind == "json"
    assert report.read == {
        "cases": 1,
        "materials": 1,
        "claims": 1,
        "sections": 1,
        "staged_requests": 0,
        "audit_entries": 0,
    }
    assert report.written == report.read
    with CaseStore(target) as store:
        claim = store.get_claim("case-j", "c1")
        assert claim is not None
        assert claim.span == (len("First block.\n\n"), len("First block.\n\nSecond block."))
        section = store.get_section("case-j", "history")
        assert section is not None
        assert (section.saved, section.approval) == (True, True)
    again = LegacyImporter(target).import_json_workspace(ws)
    assert again.already_present == ("case-j",)
    assert again.written["cases"] == 0


def test_fixture_workspace_imports(tmp_path: Path) -> None:
    source = FIXTURES / "case_a001"
    target = tmp_path / "new.sqlite3"
    report = LegacyImporter(target).import_json_workspace(source)
    n_materials = len(list((source / "materials").glob("*.json")))
    assert report.read["materials"] == n_materials
    assert report.written["materials"] == n_materials
    assert report.read["cases"] == report.written["cases"] == 1


def test_corrupt_json_error_never_echoes_content(tmp_path: Path) -> None:
    ws = _json_workspace(tmp_path)
    bad = ws / "claims" / "c1.v1.json"
    data = json.loads(bad.read_text(encoding="utf-8"))
    data["text"] = SECRET
    data["source_version"] = f"not-an-int {SECRET}"
    bad.write_text(json.dumps(data), encoding="utf-8")
    target = tmp_path / "new.sqlite3"
    with pytest.raises(LegacyImportError) as caught:
        LegacyImporter(target).import_json_workspace(ws)
    error = caught.value
    rendered = "".join(traceback.format_exception(error)) + repr(error.report) + str(error)
    assert SECRET not in rendered
    assert error.reason == "source_invalid"
    assert error.__cause__ is None
    assert error.report.read == dict.fromkeys(error.report.read, 0)
    assert not target.exists()


def test_json_not_synthetic_is_refused(tmp_path: Path) -> None:
    ws = _json_workspace(tmp_path)
    meta = json.loads((ws / "meta.json").read_text(encoding="utf-8"))
    meta["data_tier"] = "real"
    (ws / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(LegacyImportError) as caught:
        LegacyImporter(tmp_path / "new.sqlite3").import_json_workspace(ws)
    assert caught.value.reason == "source_not_synthetic"


def test_claim_citing_missing_passage_aborts_everything(tmp_path: Path) -> None:
    ws = _json_workspace(tmp_path)
    path = ws / "claims" / "c1.v1.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["source_passage_id"] = "p999"
    path.write_text(json.dumps(data), encoding="utf-8")
    target = tmp_path / "new.sqlite3"
    with pytest.raises(LegacyImportError) as caught:
        LegacyImporter(target).import_json_workspace(ws)
    assert caught.value.reason == "source_invalid"
    assert not target.exists()


def test_store_failure_midway_rolls_back_everything(
    legacy_db: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "new.sqlite3"
    calls = {"n": 0}
    original = CaseStore.put_section

    def failing(self: CaseStore, *args: object, **kwargs: object) -> object:
        calls["n"] += 1
        if calls["n"] == 3:
            raise sqlite3.OperationalError(f"disk {SECRET}")
        return original(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(CaseStore, "put_section", failing)
    with pytest.raises(LegacyImportError) as caught:
        LegacyImporter(target).import_sqlite(legacy_db)
    assert caught.value.reason == "store_failed"
    assert SECRET not in "".join(traceback.format_exception(caught.value))
    monkeypatch.undo()
    with CaseStore(target) as store:
        assert store.list_cases() == []
