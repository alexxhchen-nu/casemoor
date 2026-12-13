"""Example tests for the SQLite CaseStore (R5.1). Property tests belong to task 6.2."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from psychtool_next.adapters.store import (
    SCHEMA_VERSION,
    CaseNotFoundError,
    CaseStore,
    InvalidIdentifierError,
    RecordNotFoundError,
    SchemaTooNewError,
    StoreConflictError,
)
from psychtool_next.adapters.store import schema as store_schema
from psychtool_next.domain.egress import ALLOWED_TRANSITIONS, EgressState, content_hash

H = "a" * 64


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "cases.sqlite3"


@pytest.fixture
def store(db_path: Path) -> Iterator[CaseStore]:
    with CaseStore(db_path) as s:
        s.create_case("alpha", "Alpha")
        s.create_case("beta", "Beta")
        yield s


def _populate(store: CaseStore, case_id: str) -> None:
    store.add_material(case_id, id="m1", version=1, kind="txt", text_hash=H)
    store.add_claim(case_id, id="c1", material_id="m1", span=(0, 5), text="hello", status="open")
    store.put_section(
        case_id, id="s1", key="history", text="body", saved=True, approval=True, updated_at="t0"
    )
    store.save_staged(
        case_id,
        id="r1",
        content="payload",
        content_hash=content_hash("payload"),
        destination="fake",
        source_versions=(("m1", 1),),
        state=EgressState.PREPARED,
    )
    store.append_audit(case_id, action="section.save", actor="clinician")


def test_connection_defaults_and_version(db_path: Path, store: CaseStore) -> None:
    raw = sqlite3.connect(db_path)
    try:
        assert raw.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert raw.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    finally:
        raw.close()


def test_round_trip_in_one_case(store: CaseStore) -> None:
    _populate(store, "alpha")
    assert store.get_case("alpha") is not None
    assert store.get_material("alpha", "m1") is not None
    claim = store.get_claim("alpha", "c1")
    assert claim is not None and claim.span == (0, 5) and claim.status == "open"
    section = store.get_section("alpha", "history")
    assert section is not None and section.saved and section.approval
    staged = store.get_staged("alpha", "r1")
    assert staged is not None
    assert staged.state is EgressState.PREPARED
    assert staged.source_versions == (("m1", 1),)
    assert len(store.list_audit("alpha")) == 1


def test_same_ids_in_two_cases_do_not_collide(store: CaseStore) -> None:
    _populate(store, "alpha")
    _populate(store, "beta")
    store.set_claim_status("alpha", "c1", "accepted")
    claim_beta = store.get_claim("beta", "c1")
    assert claim_beta is not None and claim_beta.status == "open"


def test_reads_never_cross_cases_even_with_guessed_ids(store: CaseStore) -> None:
    _populate(store, "alpha")
    assert store.get_material("beta", "m1") is None
    assert store.get_claim("beta", "c1") is None
    assert store.get_section("beta", "history") is None
    assert store.get_staged("beta", "r1") is None
    assert store.list_materials("beta") == []
    assert store.list_claims("beta") == []
    assert store.list_sections("beta") == []
    assert store.list_staged("beta") == []
    assert store.list_audit("beta") == []


def test_writes_never_cross_cases(store: CaseStore) -> None:
    _populate(store, "alpha")
    with pytest.raises(RecordNotFoundError):
        store.set_claim_status("beta", "c1", "accepted")
    with pytest.raises(RecordNotFoundError):
        store.set_staged_state("beta", "r1", EgressState.BLOCKED)
    claim = store.get_claim("alpha", "c1")
    staged = store.get_staged("alpha", "r1")
    assert claim is not None and claim.status == "open"
    assert staged is not None and staged.state is EgressState.PREPARED


def test_claim_cannot_reference_another_cases_material(store: CaseStore) -> None:
    store.add_material("alpha", id="m1", version=1, kind="txt", text_hash=H)
    with pytest.raises(StoreConflictError):
        store.add_claim("beta", id="c1", material_id="m1", span=(0, 1), text="x", status="open")
    assert store.list_claims("beta") == []


def test_section_upsert_replaces_inside_case_only(store: CaseStore) -> None:
    _populate(store, "alpha")
    _populate(store, "beta")
    store.put_section(
        "alpha", id="s1", key="history", text="new", saved=False, approval=False, updated_at="t1"
    )
    alpha = store.get_section("alpha", "history")
    beta = store.get_section("beta", "history")
    assert alpha is not None and alpha.text == "new" and not alpha.saved
    assert beta is not None and beta.text == "body" and beta.approval


def test_unknown_or_malformed_case_is_rejected(store: CaseStore) -> None:
    with pytest.raises(CaseNotFoundError):
        store.add_material("ghost", id="m1", version=1, kind="txt", text_hash=H)
    with pytest.raises(CaseNotFoundError):
        store.append_audit("ghost", action="section.save", actor="clinician")
    assert store.get_case("ghost") is None
    for bad in ("", "a b", "x' OR '1'='1", "../beta", "a" * 65):
        with pytest.raises(InvalidIdentifierError):
            store.list_claims(bad)


def test_sql_metacharacters_in_ids_and_text_are_data(store: CaseStore) -> None:
    store.add_material("alpha", id="m1", version=1, kind="txt", text_hash=H)
    nasty = "x'; DROP TABLE claims; --"
    store.add_claim("alpha", id=nasty, material_id="m1", span=(0, 1), text=nasty, status="open")
    assert store.get_claim("alpha", nasty) is not None
    assert store.get_claim("alpha", "%") is None
    assert store.get_claim("beta", nasty) is None


def test_duplicate_case_and_section_key_conflict(store: CaseStore) -> None:
    with pytest.raises(StoreConflictError):
        store.create_case("alpha", "Again")
    store.put_section(
        "alpha", id="s1", key="k", text="", saved=False, approval=False, updated_at="t"
    )
    with pytest.raises(StoreConflictError):
        store.put_section(
            "alpha", id="s2", key="k", text="", saved=False, approval=False, updated_at="t"
        )


def test_foreign_keys_cascade_and_audit_restricts(db_path: Path, store: CaseStore) -> None:
    _populate(store, "alpha")
    store.create_case("gamma", "Gamma")
    store.add_material("gamma", id="m1", version=1, kind="txt", text_hash=H)
    raw = sqlite3.connect(db_path)
    try:
        raw.execute("PRAGMA foreign_keys = ON")
        with pytest.raises(sqlite3.IntegrityError):
            raw.execute("DELETE FROM cases WHERE id = ?", ("alpha",))
        raw.execute("DELETE FROM cases WHERE id = ?", ("gamma",))
        raw.commit()
    finally:
        raw.close()
    assert store.get_case("gamma") is None
    assert store.get_material("gamma", "m1") is None
    assert store.get_material("alpha", "m1") is not None


def test_audit_is_append_only(db_path: Path, store: CaseStore) -> None:
    store.append_audit("alpha", action="section.save", actor="clinician")
    raw = sqlite3.connect(db_path)
    try:
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            raw.execute("UPDATE audit_entries SET actor = 'x'")
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            raw.execute("DELETE FROM audit_entries")
    finally:
        raw.close()
    assert len(store.list_audit("alpha")) == 1


def test_audit_chain_is_per_case_and_detects_tampering(db_path: Path, store: CaseStore) -> None:
    first = store.append_audit("alpha", action="case.create", actor="clinician")
    store.append_audit("beta", action="case.create", actor="clinician")
    second = store.append_audit("alpha", action="section.save", actor="clinician")
    assert second.prev_hash == first.entry_hash
    assert store.list_audit("beta")[0].prev_hash == "0" * 64
    assert store.verify_audit_chain("alpha") and store.verify_audit_chain("beta")

    raw = sqlite3.connect(db_path)
    try:
        raw.execute("DROP TRIGGER audit_entries_no_update")
        raw.execute("UPDATE audit_entries SET actor = 'mallory' WHERE id = ?", (first.id,))
        raw.commit()
    finally:
        raw.close()
    assert not store.verify_audit_chain("alpha")
    assert store.verify_audit_chain("beta")


def test_audit_rejects_free_text(store: CaseStore) -> None:
    with pytest.raises(InvalidIdentifierError):
        store.append_audit("alpha", action="saved the note about Jane Doe", actor="clinician")
    with pytest.raises(InvalidIdentifierError):
        store.append_audit("alpha", action="section.save", actor="Jane Doe, age 9")
    assert store.list_audit("alpha") == []


def test_reopen_keeps_data(db_path: Path) -> None:
    with CaseStore(db_path) as s:
        s.create_case("alpha", "Alpha")
        s.add_material("alpha", id="m1", version=1, kind="txt", text_hash=H)
    with CaseStore(db_path) as s:
        assert s.get_material("alpha", "m1") is not None


def test_migration_upgrades_old_version_and_refuses_newer(db_path: Path) -> None:
    with CaseStore(db_path):
        pass
    raw = sqlite3.connect(db_path)
    try:
        raw.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
        raw.commit()
    finally:
        raw.close()
    with pytest.raises(SchemaTooNewError):
        CaseStore(db_path)


def test_failed_migration_leaves_version_unchanged(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_schema, "MIGRATIONS", (("CREATE TABLE ok (x)", "NOT VALID SQL"),))
    monkeypatch.setattr(store_schema, "SCHEMA_VERSION", 1)
    with pytest.raises(sqlite3.OperationalError):
        CaseStore(db_path)
    raw = sqlite3.connect(db_path)
    try:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 0
        assert raw.execute("SELECT name FROM sqlite_master WHERE name = 'ok'").fetchall() == []
    finally:
        raw.close()


def test_schema_state_check_matches_egress_states() -> None:
    ddl = " ".join(store_schema.MIGRATIONS[0])
    match = re.search(r"state IN \(([^)]*)\)", ddl)
    assert match is not None
    listed = set(re.findall(r"'(\w+)'", match.group(1)))
    assert listed == {s.value for s in EgressState}


def test_every_case_table_has_case_id_in_primary_key(db_path: Path, store: CaseStore) -> None:
    raw = sqlite3.connect(db_path)
    try:
        for table in ("materials", "claims", "sections", "staged_requests"):
            cols = raw.execute(f"PRAGMA table_info({table})").fetchall()  # fixed names
            pk = {c[1] for c in cols if c[5] > 0}
            assert "case_id" in pk, table
        audit_cols = {c[1] for c in raw.execute("PRAGMA table_info(audit_entries)").fetchall()}
        assert "case_id" in audit_cols
    finally:
        raw.close()


def test_save_staged_rejects_hash_that_does_not_match_content(store: CaseStore) -> None:
    with pytest.raises(StoreConflictError):
        store.save_staged(
            "alpha",
            id="r9",
            content="payload",
            content_hash=H,
            destination="fake",
            source_versions=(),
            state=EgressState.PREPARED,
        )
    assert store.get_staged("alpha", "r9") is None


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (source, target)
        for source in EgressState
        for target in EgressState
        if target not in ALLOWED_TRANSITIONS[source]
    ],
)
def test_set_staged_state_rejects_every_illegal_transition(
    store: CaseStore, source: EgressState, target: EgressState
) -> None:
    store.save_staged(
        "alpha",
        id="r2",
        content="x",
        content_hash=content_hash("x"),
        destination="fake",
        source_versions=(),
        state=source,
    )
    with pytest.raises(StoreConflictError):
        store.set_staged_state("alpha", "r2", target)
    staged = store.get_staged("alpha", "r2")
    assert staged is not None and staged.state is source


def test_set_staged_state_follows_the_legal_path(store: CaseStore) -> None:
    store.save_staged(
        "alpha",
        id="r2",
        content="x",
        content_hash=content_hash("x"),
        destination="fake",
        source_versions=(),
        state=EgressState.DRAFTED,
    )
    for state in (
        EgressState.PREPARED,
        EgressState.APPROVED,
        EgressState.SENDING,
        EgressState.SENT,
    ):
        store.set_staged_state("alpha", "r2", state)
    staged = store.get_staged("alpha", "r2")
    assert staged is not None and staged.state is EgressState.SENT
