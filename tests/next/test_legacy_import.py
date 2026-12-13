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
from psychtool_next.adapters.legacy_import.report import ENTITIES
from psychtool_next.adapters.legacy_import.source import LEGACY_SCHEMA_VERSION as READER_VERSION
from psychtool_next.adapters.store import SCHEMA_VERSION, CaseStore
from psychtool_next.adapters.store import schema as store_schema
from psychtool_next.adapters.store.case_store import GENESIS_PREV_HASH, entry_hash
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
    cs.save_egress_request(_request(case_id, "req-3", "approved"))
    cs.append_audit(
        case_id=case_id,
        action="egress.prepare",
        object_type="egress_request",
        object_id="req-1",
        destination="fake",
        item_count=2,
    )


EVIDENCE_COLUMNS = (
    "case_id, evidence_id, material_id, material_version, passage_id, start, end, quote,"
    " suggested_category, category_reason, suggested_role, role_reason, category, role,"
    " suggested_dimension_id, dim_state_suggested, dim_reason, dimension_choice, dimension_id,"
    " status, rules_version, dim_rules_version"
)
DIM_ID = "dim_" + "a" * 24
CONFIRMED_AT = "2026-01-05T08:00:00+00:00"


def _add_rich_rows(path: Path, case_id: str) -> None:
    """Rows the legacy test API has no helper for, inserted with the legacy foreign keys on."""
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(
            "UPDATE cases SET synthetic_confirmed_at = ? WHERE case_id = ?", (CONFIRMED_AT, case_id)
        )
        marks = ", ".join("?" * 22)
        conn.execute(
            f"INSERT INTO evidence ({EVIDENCE_COLUMNS}) VALUES ({marks})",  # noqa: S608
            (case_id, "e1", "m1", 2, "p002", 0, 5, "Secon", "behavioral_observations", "rule-1",
             "school", "role-1", "daily_living", "caregiver", DIM_ID, "needs_review", "dim-why",
             "confirmed", DIM_ID, "active", "r1", "d1"),
        )  # fmt: skip
        conn.execute(
            f"INSERT INTO evidence ({EVIDENCE_COLUMNS}) VALUES ({marks})",  # noqa: S608
            (case_id, "e2", "m1", 2, "p003", 0, 5, "Third", "other", "r", "to_confirm", "r",
             None, None, None, None, None, None, None, "superseded", "r1", None),
        )  # fmt: skip
        conn.execute(
            "INSERT INTO claim_evidence (case_id, claim_id, version, evidence_id)"
            " VALUES (?, 'c1', 1, 'e2'), (?, 'c1', 2, 'e1')",
            (case_id, case_id),
        )
        version = conn.execute(
            "SELECT MAX(version) FROM sections WHERE case_id = ? AND section_id = 'background'",
            (case_id,),
        ).fetchone()[0]
        scope = (case_id, "intake-report", "background", version)
        conn.execute(
            "INSERT INTO section_sentences (case_id, template_id, section_id, version,"
            " sentence_id, ordinal, text, state) VALUES (?, ?, ?, ?, 'sent_one', 1, 'S one.',"
            " 'verified'), (?, ?, ?, ?, 'sent_two', 2, 'S two.', 'needs_review')",
            scope + scope,
        )
        conn.execute(
            "INSERT INTO sentence_evidence (case_id, template_id, section_id, version,"
            " sentence_id, evidence_id) VALUES (?, ?, ?, ?, 'sent_one', 'e1')",
            scope,
        )
        conn.execute(
            "INSERT INTO material_token_maps (case_id, material_id, version, token, original)"
            " VALUES (?, 'm1', 2, '[NAME_1]', 'Test Child')",
            (case_id,),
        )
        conn.execute(
            "UPDATE egress_requests SET approval_mode = 'human', reviewer = 'Dr Example',"
            " approved_at = '2026-03-01T11:00:00+00:00'"
            " WHERE case_id = ? AND request_id = 'req-3'",
            (case_id,),
        )
        conn.commit()
    finally:
        conn.close()


@pytest.fixture
def legacy_db(tmp_path: Path) -> Path:
    path = tmp_path / "legacy.db"
    store = SqliteStore(path)
    _build_legacy_case(store, "case-a")
    _build_legacy_case(store, "case-b")
    store.append_audit(case_id=None, action="case.create", object_type="case", object_id="case-z")
    store._connect().close()
    _add_rich_rows(path, "case-a")
    _add_rich_rows(path, "case-b")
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


def _legacy_counts(path: Path) -> dict[str, int]:
    """Row counts taken straight from the legacy file, independent of the reader."""

    def count(table: str) -> int:
        return _legacy_count(path, f"SELECT COUNT(*) FROM {table}")  # noqa: S608 - fixed names

    conn = sqlite3.connect(path)
    try:
        cited = sum(len(json.loads(r[0])) for r in conn.execute("SELECT claim_ids FROM sections"))
    finally:
        conn.close()
    return {
        "cases": count("cases"),
        "known_names": count("known_names"),
        "materials": count("materials"),
        "paragraphs": count("passages"),
        "evidence": count("evidence"),
        "dimensions": count("dimensions"),
        "claims": count("claims"),
        "claim_evidence_links": count("claim_evidence"),
        "sections": count("sections"),
        "section_claim_links": cited,
        "sentences": count("section_sentences"),
        "sentence_evidence_links": count("sentence_evidence"),
        "staged_requests": count("egress_requests"),
        "audit_entries": count("audit_log"),
    }


def test_sqlite_import_maps_records(legacy_db: Path, tmp_path: Path) -> None:
    target = tmp_path / "new.sqlite3"
    report = LegacyImporter(target).import_sqlite(legacy_db)

    with CaseStore(target) as store:
        assert [c.id for c in store.list_cases()] == ["case-a", "case-b"]
        case = store.get_case("case-a")
        assert case is not None
        assert case.synthetic_confirmed_at == datetime.fromisoformat(CONFIRMED_AT).isoformat()
        assert store.list_known_names("case-a") == ["Test Child"]
        m1 = store.get_material("case-a", "m1")
        assert m1 is not None
        assert (m1.version, m1.kind) == (2, "case")
        assert (m1.title, m1.provider, m1.date) == ("Intake", "Dr Example", "2026-01-01")
        joined = "Intake note.\n\nSecond block v2.\n\nThird."
        assert m1.text_hash == hashlib.sha256(joined.encode()).hexdigest()
        assert [p.text for p in store.list_paragraphs("case-a", "m1")] == [
            "Intake note.",
            "Second block v2.",
            "Third.",
        ]
        assert [p.passage_id for p in store.list_paragraphs("case-a", "m1")] == [
            "p001",
            "p002",
            "p003",
        ]
        # the earlier version is kept with its own paragraphs
        versions = store.list_material_versions("case-a", "m1")
        assert [(v.version, v.is_current) for v in versions] == [(1, False), (2, True)]
        assert [p.text for p in store.list_paragraphs("case-a", "m1", 1)] == [
            "Intake note.",
            "Second block v1.",
        ]
        m2 = store.get_material("case-a", "m2")
        assert m2 is not None
        assert m2.kind == "dims"

        claim = store.get_claim("case-a", "c1")
        assert claim is not None
        start = len("Intake note.\n\n")
        assert claim.span == (start, start + len("Second block v2."))
        assert claim.status == "verified"
        assert claim.text == CLAIM_FIELDS["text"]
        assert (claim.provider_role, claim.observation_setting) == ("other_report", "school")
        assert (claim.record_time, claim.category, claim.topic) == (
            "2026-01-02",
            "behavioral_observations",
            "attention",
        )
        assert (claim.material_version, claim.passage_id) == (2, "p002")
        assert claim.evidence_ids == ("e1",)
        claim_versions = store.list_claim_versions("case-a", "c1")
        assert [(c.version, c.is_current, c.status) for c in claim_versions] == [
            (1, False, "pending"),
            (2, True, "verified"),
        ]
        assert claim_versions[0].evidence_ids == ("e2",)

        evidence = {e.id: e for e in store.list_evidence("case-a")}
        assert (evidence["e1"].category, evidence["e1"].role) == ("daily_living", "caregiver")
        assert evidence["e1"].dimension_choice == "confirmed"
        assert evidence["e1"].dimension_id == DIM_ID
        assert evidence["e1"].span == (0, 5)
        assert evidence["e2"].status == "superseded"
        dimension = store.list_dimensions("case-a")[0]
        assert (dimension.name, dimension.span, dimension.list_material_id) == (
            "Attention",
            (0, 9),
            "m2",
        )

        sections = {s.id: s for s in store.list_sections("case-a")}
        bg = sections["intake-report.background"]
        assert (bg.key, bg.text, bg.saved, bg.approval) == (
            "background",
            "Final background.",
            True,
            True,
        )
        assert bg.updated_at == datetime.fromisoformat("2026-02-02T09:00:00+00:00").isoformat()
        assert (bg.claim_ids, bg.template_version, bg.review_gate) == (("c1",), 1, "standard")
        assert [s.version for s in store.list_section_versions("case-a", bg.id)] == [1, 2]
        sentences = store.list_sentences("case-a", bg.id)
        assert [(s.id, s.ordinal, s.state, s.evidence_ids) for s in sentences] == [
            ("sent_one", 1, "verified", ("e1",)),
            ("sent_two", 2, "needs_review", ()),
        ]
        rec = sections["intake-report.recommendations"]
        assert (rec.saved, rec.approval) == (True, False)
        assert (rec.review_gate, rec.reviewer) == ("licensed_clinician", "Dr Example")
        hist = sections["intake-report.history"]
        assert (hist.saved, hist.approval, hist.text) == (False, False, "")

        staged = {r.id: r for r in store.list_staged("case-a")}
        assert staged["req-1"].state is EgressState.DRAFTED
        assert staged["req-2"].state is EgressState.SENT
        assert staged["req-1"].source_versions == (("claim:c1", 1),)
        assert staged["req-1"].destination == "http://127.0.0.1:9/v1"
        assert staged["req-1"].content_hash == content_hash(staged["req-1"].content)
        assert json.loads(staged["req-1"].content)["model"] == "m"
        history = store.get_staged_history("case-a", "req-1")
        assert history is not None
        assert history.source_status == "invalidated"
        assert (history.purpose, history.data_tier) == ("section_generation", "synthetic")
        assert history.identifier_categories == ("names",)
        assert history.source_evidence_ids == (("claim:c1", ("e1",)),)
        assert history.prepared_at == "2026-03-01T10:00:00+00:00"

    assert report.read == _legacy_counts(legacy_db)
    assert report.aborted_reason is None


def test_every_mapped_entity_is_written_as_often_as_it_was_read(
    legacy_db: Path, tmp_path: Path
) -> None:
    report = LegacyImporter(tmp_path / "new.sqlite3").import_sqlite(legacy_db)
    # a non-trivial store: nothing but audit rows and masking maps is missing
    assert all(report.read[name] > 0 for name in ENTITIES)
    for name in ENTITIES:
        if name != "audit_entries":
            assert report.written[name] == report.read[name], name
    unmapped = _unmapped(report)
    assert unmapped == {"audit_entries.unattached": 1, "material_token_maps": 2}
    assert report.read["audit_entries"] - report.written["audit_entries"] == 1
    assert all(item.field in NOTES and item.note and item.count > 0 for item in report.unmapped)
    assert report.merged_states == {"sections.status_detail": 4}


def test_written_counts_match_what_the_store_holds(legacy_db: Path, tmp_path: Path) -> None:
    target = tmp_path / "new.sqlite3"
    report = LegacyImporter(target).import_sqlite(legacy_db)
    raw = sqlite3.connect(target)
    try:
        held = {
            "cases": "cases",
            "known_names": "known_names",
            "materials": "materials",
            "paragraphs": "material_paragraphs",
            "evidence": "evidence",
            "dimensions": "dimensions",
            "claims": "claims",
            "claim_evidence_links": "claim_evidence",
            "sections": "sections",
            "section_claim_links": "section_claims",
            "sentences": "section_sentences",
            "sentence_evidence_links": "sentence_evidence",
            "staged_requests": "staged_requests",
            "audit_entries": "audit_entries",
        }
        for entity, table in held.items():
            rows = raw.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # noqa: S608
            assert rows == report.written[entity], entity
    finally:
        raw.close()


def test_approved_request_is_imported_as_prepared_and_counted(
    legacy_db: Path, tmp_path: Path
) -> None:
    target = tmp_path / "new.sqlite3"
    report = LegacyImporter(target).import_sqlite(legacy_db)
    approved = _legacy_count(
        legacy_db, "SELECT COUNT(*) FROM egress_requests WHERE status = 'approved'"
    )
    assert approved == 2
    assert report.downgraded_to_prepared == approved
    with CaseStore(target) as store:
        for case_id in ("case-a", "case-b"):
            request = store.get_staged(case_id, "req-3")
            assert request is not None
            assert request.state is EgressState.PREPARED
            history = store.get_staged_history(case_id, "req-3")
            assert history is not None
            assert history.source_status == "approved"
            assert (history.approval_mode, history.reviewer) == ("human", "Dr Example")
            assert history.approved_at == "2026-03-01T11:00:00+00:00"
            # only the states that were not approved keep their meaning
            assert store.get_staged(case_id, "req-2").state is EgressState.SENT  # type: ignore[union-attr]
        assert not any(
            r.state is EgressState.APPROVED
            for c in store.list_cases()
            for r in store.list_staged(c.id)
        )
    again = LegacyImporter(target).import_sqlite(legacy_db)
    assert again.downgraded_to_prepared == 0


def test_audit_object_fields_are_kept_in_a_valid_chain(legacy_db: Path, tmp_path: Path) -> None:
    target = tmp_path / "new.sqlite3"
    LegacyImporter(target).import_sqlite(legacy_db)
    conn = sqlite3.connect(legacy_db)
    try:
        legacy = conn.execute(
            "SELECT action, object_type, object_id, content_hash, destination, item_count, value"
            " FROM audit_log WHERE case_id = 'case-a' ORDER BY seq"
        ).fetchall()
    finally:
        conn.close()
    with CaseStore(target) as store:
        new = store.list_audit("case-a")
        assert [
            (
                a.action,
                a.object_type,
                a.object_id,
                a.content_hash,
                a.destination,
                a.item_count,
                a.value,
            )
            for a in new
        ] == [tuple(r) for r in legacy]
        assert any(a.destination == "fake" and a.item_count == 2 for a in new)
        assert store.verify_audit_chain("case-a")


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
    assert report.read == dict.fromkeys(ENTITIES, 0) | {
        "cases": 1,
        "materials": 1,
        "paragraphs": 2,
        "claims": 1,
        "sections": 1,
        "section_claim_links": 1,
        "sentences": 1,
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


# --- full mapping of the JSON workspace -------------------------------------------


def _full_json_workspace(tmp_path: Path) -> Path:
    ws = _json_workspace(tmp_path)
    (ws / "identifiers.json").write_text(
        json.dumps(["Test Child", "Test Parent"]), encoding="utf-8"
    )
    (ws / "evidence").mkdir()
    (ws / "evidence" / "m1.v1.json").write_text(
        json.dumps(
            [
                {
                    "evidence_id": "ev_one",
                    "material_id": "m1",
                    "material_version": 1,
                    "passage_id": "p002",
                    "start": 0,
                    "end": 6,
                    "quote": "Second",
                    "status": "active",
                }
            ]
        ),
        encoding="utf-8",
    )
    claim_path = ws / "claims" / "c1.v1.json"
    claim = json.loads(claim_path.read_text(encoding="utf-8"))
    claim["evidence_ids"] = ["ev_one"]
    claim_path.write_text(json.dumps(claim), encoding="utf-8")
    newer = {**claim, "version": 2, "verification_status": "verified"}
    (ws / "claims" / "c1.v2.json").write_text(json.dumps(newer), encoding="utf-8")
    section_path = ws / "sections" / "intake-report" / "history.v1.json"
    section = json.loads(section_path.read_text(encoding="utf-8"))
    section["sentences"][0]["evidence_ids"] = ["ev_one"]
    section_path.write_text(json.dumps(section), encoding="utf-8")
    return ws


def test_json_workspace_maps_every_field(tmp_path: Path) -> None:
    ws = _full_json_workspace(tmp_path)
    target = tmp_path / "new.sqlite3"
    report = LegacyImporter(target).import_json_workspace(ws)
    assert report.read == dict.fromkeys(ENTITIES, 0) | {
        "cases": 1,
        "known_names": 2,
        "materials": 1,
        "paragraphs": 2,
        "evidence": 1,
        "claims": 2,
        "claim_evidence_links": 2,
        "sections": 1,
        "section_claim_links": 1,
        "sentences": 1,
        "sentence_evidence_links": 1,
    }
    assert report.written == report.read
    assert report.unmapped == ()
    with CaseStore(target) as store:
        assert store.list_known_names("case-j") == ["Test Child", "Test Parent"]
        material = store.get_material("case-j", "m1")
        assert material is not None
        assert (material.title, material.provider, material.date) == (
            "Intake",
            "Dr Example",
            "2026-01-01",
        )
        assert [p.text for p in store.list_paragraphs("case-j", "m1")] == [
            "First block.",
            "Second block.",
        ]
        evidence = store.list_evidence("case-j")[0]
        assert (evidence.id, evidence.quote, evidence.span) == ("ev_one", "Second", (0, 6))
        versions = store.list_claim_versions("case-j", "c1")
        assert [(c.version, c.status, c.evidence_ids) for c in versions] == [
            (1, "pending", ("ev_one",)),
            (2, "verified", ("ev_one",)),
        ]
        assert versions[1].provider_role == "other_report"
        section = store.get_section("case-j", "history")
        assert section is not None
        assert section.claim_ids == ("c1",)
        assert [s.evidence_ids for s in store.list_sentences("case-j", section.id)] == [("ev_one",)]


# --- abort naming a field that has no place (R5.10) ---------------------------------


def _abort_of(importer: LegacyImporter, run: str, source: Path) -> LegacyImportError:
    with pytest.raises(LegacyImportError) as caught:
        getattr(importer, run)(source)
    return caught.value


def test_send_lock_owner_has_no_place_and_aborts_naming_it(legacy_db: Path, tmp_path: Path) -> None:
    conn = sqlite3.connect(legacy_db)
    try:
        conn.execute(
            "UPDATE egress_requests SET send_lock_owner = ? WHERE case_id = 'case-b'"
            " AND request_id = 'req-2'",
            (SECRET,),
        )
        conn.commit()
    finally:
        conn.close()
    target = tmp_path / "new.sqlite3"
    error = _abort_of(LegacyImporter(target), "import_sqlite", legacy_db)
    assert error.reason == "field_without_place"
    assert error.field == "staged_requests.send_lock_owner"
    assert error.report.aborted_field == "staged_requests.send_lock_owner"
    assert "staged_requests.send_lock_owner" in str(error)
    rendered = "".join(traceback.format_exception(error)) + repr(error.report) + str(error)
    assert SECRET not in rendered
    assert error.report.read["cases"] == 2
    assert error.report.written == dict.fromkeys(ENTITIES, 0)
    assert not target.exists()


def test_abort_leaves_an_existing_store_untouched(legacy_db: Path, tmp_path: Path) -> None:
    target = tmp_path / "new.sqlite3"
    with CaseStore(target) as store:
        store.create_case("case-other", "case-other")
    conn = sqlite3.connect(legacy_db)
    try:
        conn.execute(
            "UPDATE egress_requests SET transition_lock_owner = 'w' WHERE case_id = 'case-a'"
        )
        conn.commit()
    finally:
        conn.close()
    error = _abort_of(LegacyImporter(target), "import_sqlite", legacy_db)
    assert error.field == "staged_requests.transition_lock_owner"
    with CaseStore(target) as store:
        assert [c.id for c in store.list_cases()] == ["case-other"]
        assert store.get_case("case-a") is None


def test_unknown_json_key_aborts_without_echoing_the_key(tmp_path: Path) -> None:
    ws = _json_workspace(tmp_path)
    path = ws / "claims" / "c1.v1.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data[SECRET] = "value"
    path.write_text(json.dumps(data), encoding="utf-8")
    target = tmp_path / "new.sqlite3"
    error = _abort_of(LegacyImporter(target), "import_json_workspace", ws)
    assert (error.reason, error.field) == ("field_without_place", "claims.unrecognized_field")
    assert SECRET not in "".join(traceback.format_exception(error)) + repr(error.report)
    assert not target.exists()


@pytest.mark.parametrize("directory", ["drafts", "reviews"])
def test_json_drafts_and_reviews_have_no_place(tmp_path: Path, directory: str) -> None:
    ws = _json_workspace(tmp_path)
    (ws / directory / "d1.v1.json").write_text("{}", encoding="utf-8")
    error = _abort_of(LegacyImporter(tmp_path / "new.sqlite3"), "import_json_workspace", ws)
    assert (error.reason, error.field) == ("field_without_place", directory)


def test_reference_to_a_missing_claim_aborts_naming_the_field(tmp_path: Path) -> None:
    ws = _json_workspace(tmp_path)
    path = ws / "sections" / "intake-report" / "history.v1.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["claim_ids"] = ["c1", "c404"]
    path.write_text(json.dumps(data), encoding="utf-8")
    error = _abort_of(LegacyImporter(tmp_path / "new.sqlite3"), "import_json_workspace", ws)
    assert (error.reason, error.field) == ("field_without_place", "sections.claim_ids")


def test_reference_to_missing_evidence_aborts_naming_the_field(tmp_path: Path) -> None:
    ws = _json_workspace(tmp_path)
    path = ws / "claims" / "c1.v1.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["evidence_ids"] = ["ev_missing"]
    path.write_text(json.dumps(data), encoding="utf-8")
    error = _abort_of(LegacyImporter(tmp_path / "new.sqlite3"), "import_json_workspace", ws)
    assert (error.reason, error.field) == ("field_without_place", "claim_evidence_links")


def test_abort_never_names_a_field_outside_the_closed_list(tmp_path: Path) -> None:
    importer = LegacyImporter(tmp_path / "new.sqlite3")
    error = importer._abort("field_without_place", "json", {}, SECRET)
    assert error.field is None
    assert SECRET not in str(error) + repr(error.report)


# --- migration of a v1 store through the importer (R5.6) ------------------------------


def _make_v1_store(path: Path) -> None:
    """A case store as the first release wrote it, with one case and a valid audit chain."""
    raw = sqlite3.connect(path, isolation_level=None)
    try:
        for statement in store_schema.MIGRATIONS[0]:
            raw.execute(statement)
        raw.execute("PRAGMA user_version = 1")
        raw.execute("INSERT INTO cases VALUES ('case-old', 'Old', '2025-01-01T00:00:00+00:00')")
        raw.execute("INSERT INTO materials VALUES ('case-old', 'm9', 4, 'case', ?)", ("e" * 64,))
        raw.execute(
            "INSERT INTO claims VALUES ('case-old', 'c9', 'm9', 1, 5, 'old claim', 'verified')"
        )
        raw.execute("INSERT INTO sections VALUES ('case-old', 's9', 'k9', 'old text', 1, 1, 'u9')")
        raw.execute(
            "INSERT INTO staged_requests"
            " VALUES ('case-old', 'r9', 'body', ?, 'fake', '[]', 'sent')",
            (content_hash("body"),),
        )
        digest = entry_hash(
            "case-old", "section.save", "2025-01-02T00:00:00+00:00", "me", GENESIS_PREV_HASH
        )
        raw.execute(
            "INSERT INTO audit_entries (case_id, action, at, actor, prev_hash, entry_hash)"
            " VALUES ('case-old', 'section.save', '2025-01-02T00:00:00+00:00', 'me', ?, ?)",
            (GENESIS_PREV_HASH, digest),
        )
    finally:
        raw.close()


def test_import_into_a_v1_store_migrates_it_and_keeps_its_rows(
    legacy_db: Path, tmp_path: Path
) -> None:
    target = tmp_path / "old.sqlite3"
    _make_v1_store(target)
    raw = sqlite3.connect(target)
    try:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 1
    finally:
        raw.close()

    report = LegacyImporter(target).import_sqlite(legacy_db)

    assert report.written["cases"] == 2
    raw = sqlite3.connect(target)
    try:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert raw.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        raw.close()
    with CaseStore(target) as store:
        assert [c.id for c in store.list_cases()] == ["case-a", "case-b", "case-old"]
        # the v1 case survived with every row and gained the empty v2 fields
        old_material = store.get_material("case-old", "m9")
        assert old_material is not None
        assert (old_material.version, old_material.text_hash, old_material.title) == (
            4,
            "e" * 64,
            "",
        )
        old_claim = store.get_claim("case-old", "c9")
        assert old_claim is not None
        assert (old_claim.span, old_claim.status, old_claim.material_version) == (
            (1, 5),
            "verified",
            4,
        )
        old_section = store.get_section("case-old", "k9")
        assert old_section is not None
        assert (old_section.text, old_section.claim_ids, old_section.review_gate) == (
            "old text",
            (),
            "standard",
        )
        old_request = store.get_staged("case-old", "r9")
        assert old_request is not None
        assert old_request.state is EgressState.SENT
        assert store.verify_audit_chain("case-old")
        assert store.get_case("case-old") is not None
        # the imported cases are complete at the new shape
        assert len(store.list_claim_versions("case-a", "c1")) == 2
        assert [s.id for s in store.list_sentences("case-a", "intake-report.background")] == [
            "sent_one",
            "sent_two",
        ]
        assert store.verify_audit_chain("case-a")
    # running it again on the migrated file changes nothing
    again = LegacyImporter(target).import_sqlite(legacy_db)
    assert again.written == dict.fromkeys(ENTITIES, 0)
    assert again.already_present == ("case-a", "case-b")


def test_import_into_a_v1_store_is_refused_when_a_case_id_collides(
    legacy_db: Path, tmp_path: Path
) -> None:
    target = tmp_path / "old.sqlite3"
    _make_v1_store(target)
    raw = sqlite3.connect(target)
    try:
        raw.execute("INSERT INTO cases VALUES ('case-a', 'case-a', '2025-01-01T00:00:00+00:00')")
        raw.commit()
    finally:
        raw.close()
    error = _abort_of(LegacyImporter(target), "import_sqlite", legacy_db)
    assert error.reason == "conflict_existing_case"
    with CaseStore(target) as store:
        assert store.list_materials("case-b") == []
        assert store.list_materials("case-a") == []
