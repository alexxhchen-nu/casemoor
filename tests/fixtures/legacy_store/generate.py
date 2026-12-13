"""One-time generator for the synthetic legacy-store fixtures in this directory.

Run it ONCE, while the legacy ``psychtool`` package still exists, from the repository root::

    .venv\\Scripts\\python tests\\fixtures\\legacy_store\\generate.py [--force]

It builds the same synthetic scenarios the ``LegacyImporter`` tests used to build at test
time with the legacy code, and writes the results next to this file:

- ``rich_wal.db``          legacy SQLite schema v9, WAL mode, two cases with every mapped
                           entity plus one audit row that belongs to no case
- ``minimal_wal.db``       schema v9, WAL mode, one case and nothing else
- ``minimal_rollback.db``  schema v9, rollback-journal mode (header bytes 18-19 = 1), one case
- ``json_workspace/``      legacy JSON workspace of case ``case-j``

All content is synthetic (placeholder names such as "Test Child" and "Dr Example"). No real
case data is read or written. The tests never open these files in place; they copy them
into ``tmp_path`` first.

Recommendation: delete this script together with the legacy package (task 3.3). The
fixtures are plain files and stay valid without it; ``README.md`` documents their content,
so the script is not needed as documentation. Keeping it would leave a file that cannot run.
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))  # repository root, for the legacy package

from psychtool.core.egress import EgressRequest, OutboundEnvelope, SourceRef  # noqa: E402
from psychtool.core.workspace import (  # noqa: E402
    Passage,
    import_material,
    init_workspace,
)
from psychtool.core.claims import add_claim as legacy_add_claim  # noqa: E402,I001
from psychtool.core.sections import save_section as legacy_save_section  # noqa: E402
from psychtool.store.sqlite_store import SqliteStore  # noqa: E402

SECRET = "ZEBRA-MARKER-7731"  # synthetic marker; tests assert it never leaks into errors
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
EVIDENCE_COLUMNS = (
    "case_id, evidence_id, material_id, material_version, passage_id, start, end, quote,"
    " suggested_category, category_reason, suggested_role, role_reason, category, role,"
    " suggested_dimension_id, dim_state_suggested, dim_reason, dimension_choice, dimension_id,"
    " status, rules_version, dim_rules_version"
)
DIM_ID = "dim_" + "a" * 24
CONFIRMED_AT = "2026-01-05T08:00:00+00:00"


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


def _add_rich_rows(path: Path, case_id: str) -> None:
    """Rows the legacy API has no helper for, inserted with the legacy foreign keys on."""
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


def _settle(path: Path, journal_mode: str) -> None:
    """Fold the WAL into the main file so that exactly one file remains."""
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        mode = conn.execute(f"PRAGMA journal_mode = {journal_mode}").fetchone()[0]
        assert mode == journal_mode.lower(), mode
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
    finally:
        conn.close()
    for suffix in ("-wal", "-shm", "-journal"):
        assert not Path(f"{path}{suffix}").exists(), suffix


def _build_rich(path: Path) -> None:
    store = SqliteStore(path)
    _build_legacy_case(store, "case-a")
    _build_legacy_case(store, "case-b")
    store.append_audit(case_id=None, action="case.create", object_type="case", object_id="case-z")
    store._connect().close()  # the legacy store has no close()
    _add_rich_rows(path, "case-a")
    _add_rich_rows(path, "case-b")
    _settle(path, "WAL")


def _build_minimal(path: Path, journal_mode: str) -> None:
    store = SqliteStore(path)
    store.create_case("case-a")
    store._connect().close()
    _settle(path, journal_mode)


def _build_json_workspace(root: Path) -> None:
    ws = init_workspace(root, case_id="case-j")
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--force", action="store_true", help="overwrite existing fixtures")
    args = parser.parse_args()
    targets = ["rich_wal.db", "minimal_wal.db", "minimal_rollback.db", "json_workspace"]
    existing = [t for t in targets if (HERE / t).exists()]
    if existing and not args.force:
        sys.exit(f"refusing to overwrite {existing}; pass --force to regenerate")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        _build_rich(work / "rich_wal.db")
        _build_minimal(work / "minimal_wal.db", "WAL")
        _build_minimal(work / "minimal_rollback.db", "DELETE")
        _build_json_workspace(work / "json_workspace")
        for name in targets:
            dest = HERE / name
            if dest.is_dir():
                shutil.rmtree(dest)
            elif dest.exists():
                dest.unlink()
            src = work / name
            if src.is_dir():
                shutil.copytree(src, dest)
            else:
                shutil.copyfile(src, dest)
    for name in targets:
        print("wrote", HERE / name)


if __name__ == "__main__":
    main()
