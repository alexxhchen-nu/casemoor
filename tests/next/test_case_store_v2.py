"""Schema v2 of the CaseStore: new tables, v1 migration, atomic section + audit (R5.1, 5.6-5.8)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from psychtool_next.adapters.store import (
    SCHEMA_VERSION,
    CaseStore,
    NewDimension,
    NewEvidence,
    NewParagraph,
    NewSentence,
    RecordNotFoundError,
    SchemaTooNewError,
    StoreConflictError,
)
from psychtool_next.adapters.store import schema as store_schema

H = "a" * 64


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "v2.db"


@pytest.fixture
def store(db_path: Path) -> Iterator[CaseStore]:
    with CaseStore(db_path) as opened:
        opened.create_case("alpha", "Alpha")
        opened.create_case("beta", "Beta")
        yield opened


def _evidence(evidence_id: str, quote: str) -> NewEvidence:
    return NewEvidence(
        id=evidence_id,
        material_id="m1",
        material_version=1,
        passage_id="p001",
        span=(0, len(quote)),
        quote=quote,
        suggested_category="other",
        category_reason="r",
        suggested_role="to_confirm",
        role_reason="r",
        rules_version="rules-1",
    )


def _seed(store: CaseStore, case_id: str, marker: str) -> None:
    """Same ids in every case; the text carries ``marker`` so leaks are visible."""
    store.add_material(
        case_id,
        id="m1",
        version=1,
        kind="record",
        text_hash=H,
        title=f"title-{marker}",
        provider=f"provider-{marker}",
        date="2024-01-02",
        paragraphs=[NewParagraph(text=f"{marker} one"), NewParagraph(text=f"{marker} two")],
    )
    store.put_evidence(case_id, _evidence("e1", f"{marker} one"))
    store.put_dimension(
        case_id,
        NewDimension(
            id="d1",
            list_material_id="m1",
            list_version=1,
            passage_id="p002",
            span=(0, 3),
            name=marker,
        ),
    )
    store.add_claim(
        case_id,
        id="c1",
        material_id="m1",
        span=(0, 3),
        text=f"claim {marker}",
        status="active",
        passage_id="p001",
        provider_role="school",
        observation_setting="class",
        record_time="2024-01-02",
        category="other",
        topic=f"topic-{marker}",
        evidence_ids=["e1"],
    )
    store.put_section(
        case_id,
        id="s1",
        key="history",
        text=f"section {marker}",
        saved=True,
        approval=False,
        updated_at="2024-01-03T00:00:00+00:00",
        template_version=3,
        claim_ids=["c1"],
    )
    store.replace_sentences(
        case_id,
        "s1",
        [
            NewSentence(
                id="t1",
                ordinal=1,
                text=f"sentence {marker}",
                state="verified",
                evidence_ids=("e1",),
            )
        ],
    )


# --- isolation of every new table ------------------------------------------------


def test_every_new_table_is_isolated_between_cases(store: CaseStore) -> None:
    _seed(store, "alpha", "AAA")
    _seed(store, "beta", "BBB")
    for case_id, marker in (("alpha", "AAA"), ("beta", "BBB")):
        material = store.get_material(case_id, "m1")
        assert material is not None
        assert (material.title, material.provider) == (f"title-{marker}", f"provider-{marker}")
        paragraphs = store.list_paragraphs(case_id, "m1")
        assert [p.text for p in paragraphs] == [f"{marker} one", f"{marker} two"]
        assert [e.quote for e in store.list_evidence(case_id)] == [f"{marker} one"]
        assert [d.name for d in store.list_dimensions(case_id)] == [marker]
        claim = store.get_claim(case_id, "c1")
        assert claim is not None
        assert (claim.topic, claim.provider_role, claim.evidence_ids) == (
            f"topic-{marker}",
            "school",
            ("e1",),
        )
        section = store.get_section(case_id, "history")
        assert section is not None
        assert (section.text, section.claim_ids, section.template_version) == (
            f"section {marker}",
            ("c1",),
            3,
        )
        sentences = store.list_sentences(case_id, "s1")
        assert [(s.text, s.evidence_ids) for s in sentences] == [(f"sentence {marker}", ("e1",))]
        assert len(store.list_claim_versions(case_id, "c1")) == 1
        assert len(store.list_section_versions(case_id, "s1")) == 1
        assert len(store.list_material_versions(case_id, "m1")) == 1


def test_writes_to_one_case_leave_the_other_unchanged(store: CaseStore) -> None:
    _seed(store, "alpha", "AAA")
    _seed(store, "beta", "BBB")
    store.add_material("alpha", id="m1", version=2, kind="record", text_hash="b" * 64)
    store.put_section(
        "alpha",
        id="s1",
        key="history",
        text="new",
        saved=True,
        approval=False,
        updated_at="t",
        version=2,
        claim_ids=[],
    )
    store.replace_sentences("alpha", "s1", [])
    material = store.get_material("beta", "m1")
    assert material is not None and material.version == 1 and material.is_current
    section = store.get_section("beta", "history")
    assert section is not None and section.version == 1 and section.claim_ids == ("c1",)
    assert len(store.list_sentences("beta", "s1")) == 1
    assert len(store.list_paragraphs("beta", "m1")) == 2


def test_references_cannot_point_into_another_case(store: CaseStore) -> None:
    store.add_material(
        "alpha", id="m1", version=1, kind="r", text_hash=H, paragraphs=[NewParagraph("x")]
    )
    store.put_evidence("alpha", _evidence("e1", "x"))
    store.add_material(
        "beta", id="m2", version=1, kind="r", text_hash=H, paragraphs=[NewParagraph("y")]
    )
    # evidence of beta citing alpha's material
    with pytest.raises(StoreConflictError):
        store.put_evidence("beta", _evidence("e9", "x"))
    # claim of beta citing alpha's evidence
    with pytest.raises(StoreConflictError):
        store.add_claim(
            "beta",
            id="c1",
            material_id="m2",
            span=(0, 1),
            text="t",
            status="a",
            evidence_ids=["e1"],
        )
    # section of beta citing a claim that exists only in alpha
    store.add_claim("alpha", id="c1", material_id="m1", span=(0, 1), text="t", status="a")
    with pytest.raises(RecordNotFoundError):
        store.put_section(
            "beta", id="s1", key="k", text="t", saved=False, approval=False, updated_at="t",
            claim_ids=["c1"],
        )  # fmt: skip
    # sentence of beta citing alpha's evidence
    store.put_section(
        "beta", id="s1", key="k", text="t", saved=False, approval=False, updated_at="t"
    )
    with pytest.raises(StoreConflictError):
        store.replace_sentences(
            "beta",
            "s1",
            [NewSentence(id="t1", ordinal=1, text="x", state="verified", evidence_ids=("e1",))],
        )
    # dimension of beta naming alpha's list paragraph
    with pytest.raises(StoreConflictError):
        store.put_dimension(
            "beta",
            NewDimension(
                id="d1",
                list_material_id="m1",
                list_version=1,
                passage_id="p001",
                span=(0, 1),
                name="n",
            ),
        )


def test_new_tables_have_case_id_in_primary_key(db_path: Path, store: CaseStore) -> None:
    raw = sqlite3.connect(db_path)
    try:
        for table in (
            "materials",
            "material_paragraphs",
            "claims",
            "evidence",
            "claim_evidence",
            "dimensions",
            "sections",
            "section_claims",
            "section_sentences",
            "sentence_evidence",
        ):
            cols = raw.execute(f"PRAGMA table_info({table})").fetchall()  # fixed names
            assert "case_id" in {c[1] for c in cols if c[5] > 0}, table
    finally:
        raw.close()


# --- versions --------------------------------------------------------------------


def test_new_version_keeps_old_one_and_moves_current_marker(store: CaseStore) -> None:
    store.add_material(
        "alpha", id="m1", version=1, kind="r", text_hash=H, paragraphs=[NewParagraph("a")]
    )
    store.add_material("alpha", id="m1", version=2, kind="r", text_hash="b" * 64)
    versions = store.list_material_versions("alpha", "m1")
    assert [(v.version, v.is_current) for v in versions] == [(1, False), (2, True)]
    current = store.get_material("alpha", "m1")
    assert current is not None and current.version == 2
    assert [p.text for p in store.list_paragraphs("alpha", "m1", 1)] == ["a"]
    assert store.list_paragraphs("alpha", "m1") == []
    with pytest.raises(StoreConflictError):
        store.add_material("alpha", id="m1", version=2, kind="r", text_hash=H)


# --- v1 -> v2 migration ----------------------------------------------------------


def _make_v1(path: Path) -> None:
    raw = sqlite3.connect(path, isolation_level=None)
    try:
        for statement in store_schema.MIGRATIONS[0]:
            raw.execute(statement)
        raw.execute("PRAGMA user_version = 1")
        raw.execute("INSERT INTO cases VALUES ('alpha', 'Alpha', 'c1'), ('beta', 'Beta', 'c2')")
        raw.execute("INSERT INTO materials VALUES ('alpha', 'm1', 3, 'record', ?)", (H,))
        raw.execute("INSERT INTO materials VALUES ('beta', 'm1', 1, 'note', ?)", ("b" * 64,))
        raw.execute("INSERT INTO claims VALUES ('alpha', 'c1', 'm1', 2, 9, 'claim a', 'active')")
        raw.execute("INSERT INTO claims VALUES ('beta', 'c1', 'm1', 0, 4, 'claim b', 'rejected')")
        raw.execute("INSERT INTO sections VALUES ('alpha', 's1', 'history', 'text a', 1, 1, 'u1')")
        raw.execute("INSERT INTO sections VALUES ('beta', 's1', 'history', 'text b', 0, 0, 'u2')")
        raw.execute(
            "INSERT INTO staged_requests VALUES ('alpha', 'r1', 'body', ?, 'fake', '[[\"m1\", 3]]', 'drafted')",
            (H,),
        )
        raw.execute("INSERT INTO audit_entries (case_id, action, at, actor, prev_hash, entry_hash)"
                    " VALUES ('alpha', 'section.save', 't', 'me', ?, ?)", ("0" * 64, "c" * 64))  # fmt: skip
    finally:
        raw.close()


def test_v1_database_migrates_to_v2_preserving_every_row(db_path: Path) -> None:
    _make_v1(db_path)
    with CaseStore(db_path) as migrated:
        assert [c.id for c in migrated.list_cases()] == ["alpha", "beta"]
        material = migrated.get_material("alpha", "m1")
        assert material is not None
        assert (material.version, material.kind, material.text_hash) == (3, "record", H)
        assert material.is_current and material.title == "" and material.provider == ""
        claim = migrated.get_claim("alpha", "c1")
        assert claim is not None
        assert (claim.span, claim.text, claim.status) == ((2, 9), "claim a", "active")
        assert (claim.material_version, claim.version, claim.is_current) == (3, 1, True)
        other = migrated.get_claim("beta", "c1")
        assert other is not None and (other.text, other.material_version) == ("claim b", 1)
        section = migrated.get_section("alpha", "history")
        assert section is not None
        assert (section.text, section.saved, section.approval, section.updated_at) == (
            "text a",
            True,
            True,
            "u1",
        )
        assert (section.review_gate, section.reviewer, section.claim_ids) == ("standard", None, ())
        staged = migrated.get_staged("alpha", "r1")
        assert staged is not None and staged.source_versions == (("m1", 3),)
        audit = migrated.list_audit("alpha")
        assert [(a.action, a.entry_hash) for a in audit] == [("section.save", "c" * 64)]
        # the migrated file is writable at the new shape
        migrated.add_material("alpha", id="m1", version=4, kind="record", text_hash=H)
    raw = sqlite3.connect(db_path)
    try:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION == 2
        assert raw.execute("PRAGMA foreign_key_check").fetchall() == []
        # the audit triggers survived the table rebuilds
        with pytest.raises(sqlite3.DatabaseError):
            raw.execute("DELETE FROM audit_entries")
    finally:
        raw.close()


def test_failed_v1_migration_rolls_back_and_keeps_v1_rows(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _make_v1(db_path)
    broken = (*store_schema.MIGRATIONS[1][:6], "NOT VALID SQL")
    monkeypatch.setattr(store_schema, "MIGRATIONS", (store_schema.MIGRATIONS[0], broken))
    monkeypatch.setattr(store_schema, "SCHEMA_VERSION", 2)
    with pytest.raises(sqlite3.DatabaseError):
        CaseStore(db_path)
    raw = sqlite3.connect(db_path)
    try:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 1
        assert raw.execute("SELECT count(*) FROM claims").fetchone()[0] == 2
        names = {r[0] for r in raw.execute("SELECT name FROM sqlite_master")}
        assert "materials_new" not in names and "claims_new" not in names
    finally:
        raw.close()


def test_newer_database_is_refused_untouched(db_path: Path) -> None:
    _make_v1(db_path)
    raw = sqlite3.connect(db_path)
    raw.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    raw.close()
    with pytest.raises(SchemaTooNewError):
        CaseStore(db_path)
    raw = sqlite3.connect(db_path)
    try:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION + 1
        assert raw.execute("SELECT count(*) FROM claims").fetchone()[0] == 2
        assert "evidence" not in {r[0] for r in raw.execute("SELECT name FROM sqlite_master")}
    finally:
        raw.close()


# --- section + audit in one transaction ------------------------------------------


def test_save_section_with_audit_writes_both_and_keeps_chain(store: CaseStore) -> None:
    _seed(store, "alpha", "AAA")
    section, entry = store.save_section_with_audit(
        "alpha",
        id="s1",
        key="history",
        text="edited",
        saved=True,
        approval=True,
        updated_at="t",
        action="section.save",
        actor="clinician",
        review_gate="licensed_clinician",
        reviewer="dr_x",
    )
    assert section.claim_ids == ("c1",)  # None keeps the cited claims
    assert (section.review_gate, section.reviewer, section.template_version) == (
        "licensed_clinician",
        "dr_x",
        3,
    )
    assert [a.id for a in store.list_audit("alpha")] == [entry.id]
    assert store.verify_audit_chain("alpha")


def test_failed_audit_rolls_back_the_section_write(store: CaseStore) -> None:
    _seed(store, "alpha", "AAA")
    with pytest.raises(Exception, match="audit action"):
        store.save_section_with_audit(
            "alpha", id="s1", key="history", text="LOST", saved=True, approval=True,
            updated_at="t", action="Bad Action", actor="clinician", claim_ids=[],
        )  # fmt: skip
    section = store.get_section("alpha", "history")
    assert section is not None
    assert section.text == "section AAA" and section.claim_ids == ("c1",)
    assert store.list_audit("alpha") == []


def test_failed_section_write_leaves_no_audit_entry(store: CaseStore) -> None:
    _seed(store, "alpha", "AAA")
    with pytest.raises(RecordNotFoundError):
        store.save_section_with_audit(
            "alpha", id="s1", key="history", text="LOST", saved=True, approval=False,
            updated_at="t", action="section.save", actor="clinician", claim_ids=["missing"],
        )  # fmt: skip
    section = store.get_section("alpha", "history")
    assert section is not None and section.text == "section AAA"
    assert store.list_audit("alpha") == []
    # the connection is usable afterwards (no stuck transaction)
    store.append_audit("alpha", action="section.save", actor="clinician")


def test_section_claims_are_persisted_and_replaced_in_order(store: CaseStore) -> None:
    store.add_material("alpha", id="m1", version=1, kind="r", text_hash=H)
    for claim_id in ("c1", "c2", "c3"):
        store.add_claim(
            "alpha", id=claim_id, material_id="m1", span=(0, 1), text=claim_id, status="a"
        )
    store.save_section_with_audit(
        "alpha", id="s1", key="k", text="t", saved=False, approval=False, updated_at="t",
        action="section.store_model_output", actor="model", claim_ids=["c3", "c1", "c3"],
    )  # fmt: skip
    section = store.get_section("alpha", "k")
    assert section is not None and section.claim_ids == ("c3", "c1")
    store.save_section_with_audit(
        "alpha", id="s1", key="k", text="t2", saved=True, approval=False, updated_at="t",
        action="section.save", actor="clinician", claim_ids=["c2"],
    )  # fmt: skip
    section = store.get_section("alpha", "k")
    assert section is not None and section.claim_ids == ("c2",)
    assert [a.action for a in store.list_audit("alpha")] == [
        "section.store_model_output",
        "section.save",
    ]


def test_section_version_numbering_ignores_other_cases(store: CaseStore) -> None:
    for version in (1, 2):
        store.put_section(
            "beta", id="s1", key="k", text="b", saved=True, approval=False, updated_at="t",
            version=version,
        )  # fmt: skip
    created = store.put_section(
        "alpha", id="s1", key="k", text="a", saved=True, approval=False, updated_at="t"
    )
    assert created.version == 1
    assert [s.version for s in store.list_section_versions("beta", "s1")] == [1, 2]
