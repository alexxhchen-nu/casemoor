"""Read-only readers for the two legacy layouts.

- ``read_sqlite`` opens the legacy SQLite file in URI ``mode=ro`` and runs
  fixed SELECT statements. No value is formatted into SQL text.
- ``read_json_workspace`` reads the ADR 0005 JSON workspace directory with
  plain file reads.

Neither reader imports the legacy ``psychtool`` package. Errors are
``SourceError`` with a fixed reason code and never carry file content.
Rows that hold local reversible redaction maps (``material_token_maps``) are
only counted, never read.
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from psychtool_next.adapters.legacy_import.report import SourceError
from psychtool_next.adapters.legacy_import.source import (
    LEGACY_SCHEMA_VERSION,
    SrcAudit,
    SrcBundle,
    SrcCase,
    SrcClaim,
    SrcMaterial,
    SrcSection,
    SrcStaged,
)

_VERSIONED_FILE = re.compile(r"^(.+)\.v(\d+)\.json$")
_SECTION_STATUSES = frozenset({"empty", "draft", "needs_review", "approved"})
_REVIEW_GATES = frozenset({"standard", "licensed_clinician"})


# --- value checks (fixed reason codes only) ------------------------------------


def _invalid() -> SourceError:
    return SourceError("source_invalid")


def _str(value: Any) -> str:
    if not isinstance(value, str):
        raise _invalid()
    return value


def _int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _invalid()
    return value


def _opt_str(value: Any) -> str | None:
    return None if value is None else _str(value)


def _canonical_envelope(raw: Any) -> str:
    """Canonical JSON text of an envelope given as a JSON string or an object."""
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
        return json.dumps(parsed, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        raise _invalid() from None


def _refs(raw: Any) -> tuple[tuple[tuple[str, str, int], ...], bool]:
    """Source refs as (kind, id, version) plus whether any carried evidence ids."""
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        raise _invalid() from None
    if not isinstance(parsed, list):
        raise _invalid()
    refs: list[tuple[str, str, int]] = []
    has_evidence = False
    for ref in parsed:
        if not isinstance(ref, dict):
            raise _invalid()
        refs.append((_str(ref.get("kind")), _str(ref.get("id")), _int(ref.get("version"))))
        if ref.get("evidence_ids"):
            has_evidence = True
    return tuple(refs), has_evidence


def _json_len(raw: Any) -> int:
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        raise _invalid() from None
    if parsed is None:
        return 0
    if not isinstance(parsed, list):
        raise _invalid()
    return len(parsed)


def _present(names: dict[str, Any]) -> tuple[str, ...]:
    """Names whose value is set (not None) in the given mapping."""
    return tuple(name for name, value in names.items() if value is not None)


def _check_tier(tier: Any) -> None:
    if _str(tier) != "synthetic":
        raise SourceError("source_not_synthetic")


# --- SQLite --------------------------------------------------------------------


def _ro_uri(path: Path) -> str:
    return path.resolve().as_uri() + "?mode=ro"


def read_sqlite(path: str | Path) -> SrcBundle:
    source = Path(path)
    if not source.is_file():
        raise SourceError("source_unreadable")
    try:
        conn = sqlite3.connect(_ro_uri(source), uri=True)
    except sqlite3.Error:
        raise SourceError("source_unreadable") from None
    try:
        return _read_sqlite(conn)
    except SourceError:
        raise
    except sqlite3.Error:
        raise SourceError("source_invalid") from None
    finally:
        conn.close()


def _scalar(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> int:
    row = conn.execute(sql, params).fetchone()
    return int(row[0]) if row else 0


def _read_sqlite(conn: sqlite3.Connection) -> SrcBundle:
    if _scalar(conn, "PRAGMA user_version") != LEGACY_SCHEMA_VERSION:
        raise SourceError("source_unsupported_version")
    case_rows = conn.execute(
        "SELECT case_id, data_tier, created_at, synthetic_confirmed_at FROM cases ORDER BY case_id"
    ).fetchall()
    for row in case_rows:
        _check_tier(row[1])
    case_ids = {_str(row[0]) for row in case_rows}

    audit_by_case: dict[str, list[SrcAudit]] = {cid: [] for cid in case_ids}
    unattached = 0
    audit_rows = conn.execute(
        "SELECT case_id, ts, action, object_type, object_id, content_hash, destination,"
        " item_count, value FROM audit_log ORDER BY seq"
    ).fetchall()
    for row in audit_rows:
        cid = row[0]
        if not isinstance(cid, str) or cid not in case_ids:
            unattached += 1
            continue
        names = ["audit_entries.object_type", "audit_entries.object_id"]
        names.append("audit_entries.legacy_chain_hashes")
        names += [
            f"audit_entries.{col}"
            for col, val in (
                ("content_hash", row[5]),
                ("destination", row[6]),
                ("item_count", row[7]),
                ("value", row[8]),
            )
            if val is not None
        ]
        audit_by_case[cid].append(
            SrcAudit(action=_str(row[2]), ts=_str(row[1]), unmapped=tuple(names))
        )

    cases: list[SrcCase] = []
    for row in case_rows:
        cid = _str(row[0])
        cases.append(
            SrcCase(
                case_id=cid,
                created_at=_str(row[2]),
                materials=_sqlite_materials(conn, cid),
                claims=_sqlite_claims(conn, cid),
                sections=_sqlite_sections(conn, cid),
                staged=_sqlite_staged(conn, cid),
                audit=tuple(audit_by_case[cid]),
                unmapped=_sqlite_case_counts(conn, cid, row[3] is not None),
            )
        )
    return SrcBundle(kind="sqlite", cases=tuple(cases), unattached_audit_rows=unattached)


def _sqlite_case_counts(
    conn: sqlite3.Connection, cid: str, confirmed: bool
) -> tuple[tuple[str, int], ...]:
    p = (cid,)
    counts = (
        ("cases.synthetic_confirmed_at", 1 if confirmed else 0),
        (
            "cases.known_names",
            _scalar(conn, "SELECT COUNT(*) FROM known_names WHERE case_id = ?", p),
        ),
        ("evidence", _scalar(conn, "SELECT COUNT(*) FROM evidence WHERE case_id = ?", p)),
        (
            "claim_evidence_links",
            _scalar(conn, "SELECT COUNT(*) FROM claim_evidence WHERE case_id = ?", p),
        ),
        ("dimensions", _scalar(conn, "SELECT COUNT(*) FROM dimensions WHERE case_id = ?", p)),
        (
            "section_sentences",
            _scalar(conn, "SELECT COUNT(*) FROM section_sentences WHERE case_id = ?", p),
        ),
        (
            "sentence_evidence_links",
            _scalar(conn, "SELECT COUNT(*) FROM sentence_evidence WHERE case_id = ?", p),
        ),
        (
            "material_token_maps",
            _scalar(conn, "SELECT COUNT(*) FROM material_token_maps WHERE case_id = ?", p),
        ),
    )
    return tuple(item for item in counts if item[1] > 0)


def _sqlite_materials(conn: sqlite3.Connection, cid: str) -> tuple[SrcMaterial, ...]:
    out: list[SrcMaterial] = []
    rows = conn.execute(
        "SELECT material_id, version, kind FROM materials WHERE case_id = ?"
        " ORDER BY material_id, version",
        (cid,),
    ).fetchall()
    for row in rows:
        passages = conn.execute(
            "SELECT passage_id, text FROM passages"
            " WHERE case_id = ? AND material_id = ? AND version = ? ORDER BY position",
            (cid, row[0], row[1]),
        ).fetchall()
        out.append(
            SrcMaterial(
                id=_str(row[0]),
                version=_int(row[1]),
                kind=_str(row[2]),
                passages=tuple((_str(p[0]), _str(p[1])) for p in passages),
                unmapped=(
                    "materials.title",
                    "materials.provider",
                    "materials.date",
                    "materials.passages",
                ),
            )
        )
    return tuple(out)


def _sqlite_claims(conn: sqlite3.Connection, cid: str) -> tuple[SrcClaim, ...]:
    out: list[SrcClaim] = []
    rows = conn.execute(
        "SELECT claim_id, version, source_document_id, source_version, source_passage_id,"
        " event_time, text, verification_status FROM claims WHERE case_id = ?"
        " ORDER BY claim_id, version",
        (cid,),
    ).fetchall()
    for row in rows:
        names = [
            "claims.provider_role",
            "claims.observation_setting",
            "claims.record_time",
            "claims.category",
            "claims.topic",
            "claims.source_locator",
        ]
        if row[5] is not None:
            names.append("claims.event_time")
        out.append(
            SrcClaim(
                id=_str(row[0]),
                version=_int(row[1]),
                source_document_id=_str(row[2]),
                source_version=_int(row[3]),
                source_passage_id=_str(row[4]),
                text=_str(row[6]),
                status=_str(row[7]),
                unmapped=tuple(names),
            )
        )
    return tuple(out)


def _section_names(
    status: str, claim_count: int, gate: str, reviewer: str | None, sentences: int
) -> tuple[str, ...]:
    names = ["sections.template_version"]
    if claim_count:
        names.append("sections.claim_ids")
    if gate != "standard":
        names.append("sections.review_gate")
    if reviewer is not None:
        names.append("sections.reviewer")
    if status in ("draft", "needs_review"):
        names.append("sections.status_detail")
    if sentences:
        names.append("sections.sentences")
    return tuple(names)


def _sqlite_sections(conn: sqlite3.Connection, cid: str) -> tuple[SrcSection, ...]:
    out: list[SrcSection] = []
    rows = conn.execute(
        "SELECT template_id, section_id, version, text, claim_ids, status, review_gate,"
        " reviewer, updated_at FROM sections WHERE case_id = ?"
        " ORDER BY template_id, section_id, version",
        (cid,),
    ).fetchall()
    for row in rows:
        status = _str(row[5])
        gate = _str(row[6])
        if status not in _SECTION_STATUSES or gate not in _REVIEW_GATES:
            raise _invalid()
        sentences = _scalar(
            conn,
            "SELECT COUNT(*) FROM section_sentences"
            " WHERE case_id = ? AND template_id = ? AND section_id = ? AND version = ?",
            (cid, row[0], row[1], row[2]),
        )
        out.append(
            SrcSection(
                template_id=_str(row[0]),
                section_id=_str(row[1]),
                version=_int(row[2]),
                text=_str(row[3]),
                status=status,
                updated_at=_str(row[8]),
                unmapped=_section_names(
                    status, _json_len(row[4]), gate, _opt_str(row[7]), sentences
                ),
            )
        )
    return tuple(out)


def _staged_names(
    values: dict[str, Any], identifier_categories: int, has_evidence: bool
) -> tuple[str, ...]:
    names = ["staged_requests.purpose", "staged_requests.data_tier", "staged_requests.legacy_hash"]
    names += [f"staged_requests.{name}" for name in _present(values)]
    if identifier_categories:
        names.append("staged_requests.identifier_categories")
    if has_evidence:
        names.append("staged_requests.source_ref_evidence_ids")
    return tuple(names)


def _sqlite_staged(conn: sqlite3.Connection, cid: str) -> tuple[SrcStaged, ...]:
    out: list[SrcStaged] = []
    rows = conn.execute(
        "SELECT request_id, provider_base_url, envelope, source_refs, identifier_categories,"
        " status, approval_mode, reviewer, approval_reason, prepared_at, approved_at, sent_at,"
        " send_lock_owner, transition_lock_owner FROM egress_requests WHERE case_id = ?"
        " ORDER BY request_id",
        (cid,),
    ).fetchall()
    for row in rows:
        refs, has_evidence = _refs(row[3])
        optional = {
            "approval_mode": row[6],
            "reviewer": row[7],
            "approval_reason": row[8],
            "prepared_at": row[9],
            "approved_at": row[10],
            "sent_at": row[11],
            "send_lock_owner": row[12],
            "transition_lock_owner": row[13],
        }
        out.append(
            SrcStaged(
                request_id=_str(row[0]),
                status=_str(row[5]),
                destination=_str(row[1]),
                envelope=_canonical_envelope(row[2]),
                refs=refs,
                unmapped=_staged_names(optional, _json_len(row[4]), has_evidence),
            )
        )
    return tuple(out)


# --- JSON workspace --------------------------------------------------------------


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        raise SourceError("source_unreadable") from None
    except ValueError:
        raise _invalid() from None


def _object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _invalid()
    return value


def _versioned_files(directory: Path) -> list[tuple[str, int, Path]]:
    if not directory.is_dir():
        return []
    found: list[tuple[str, int, Path]] = []
    for path in sorted(directory.iterdir()):
        match = _VERSIONED_FILE.match(path.name)
        if match and path.is_file():
            found.append((match.group(1), int(match.group(2)), path))
    return found


def read_json_workspace(workspace: str | Path) -> SrcBundle:
    root = Path(workspace)
    meta_path = root / "meta.json"
    if not meta_path.is_file():
        raise SourceError("source_unreadable")
    meta = _object(_load_json(meta_path))
    case_id = _str(meta.get("case_id"))
    _check_tier(meta.get("data_tier", "synthetic"))
    created_at = _str(meta.get("created_at"))

    names_path = root / "identifiers.json"
    known_names = 0
    if names_path.is_file():
        raw = _load_json(names_path)
        known_names = len(raw) if isinstance(raw, list) else 0

    materials = _json_materials(root / "materials", case_id)
    claims, evidence_links = _json_claims(root / "claims", case_id)
    sections, sentence_count = _json_sections(root / "sections", case_id)
    staged = _json_staged(root / "egress", case_id)
    counts = (
        ("cases.known_names", known_names),
        ("claim_evidence_links", evidence_links),
        ("section_sentences", sentence_count),
    )
    case = SrcCase(
        case_id=case_id,
        created_at=created_at,
        materials=materials,
        claims=claims,
        sections=sections,
        staged=staged,
        unmapped=tuple(item for item in counts if item[1] > 0),
    )
    return SrcBundle(kind="json", cases=(case,))


def _entity_file(name: str, version: int, path: Path, case_id: str) -> dict[str, Any]:
    data = _object(_load_json(path))
    if (
        _str(data.get("id", data.get("section_id"))) != name
        or _int(data.get("version")) != version
        or _str(data.get("case_id")) != case_id
    ):
        raise _invalid()
    return data


def _json_materials(directory: Path, case_id: str) -> tuple[SrcMaterial, ...]:
    out: list[SrcMaterial] = []
    for name, version, path in _versioned_files(directory):
        data = _entity_file(name, version, path, case_id)
        raw_passages = data.get("passages")
        if not isinstance(raw_passages, list):
            raise _invalid()
        passages: list[tuple[str, str]] = []
        for item in raw_passages:
            entry = _object(item)
            passages.append((_str(entry.get("id")), _str(entry.get("text"))))
        _str(data.get("title"))
        _str(data.get("provider"))
        _str(data.get("date"))
        out.append(
            SrcMaterial(
                id=name,
                version=version,
                kind=_str(data.get("kind", "case")),
                passages=tuple(passages),
                unmapped=(
                    "materials.title",
                    "materials.provider",
                    "materials.date",
                    "materials.passages",
                ),
            )
        )
    return tuple(out)


def _json_claims(directory: Path, case_id: str) -> tuple[tuple[SrcClaim, ...], int]:
    out: list[SrcClaim] = []
    links = 0
    for name, version, path in _versioned_files(directory):
        data = _entity_file(name, version, path, case_id)
        for key in ("provider_role", "observation_setting", "record_time", "category", "topic"):
            _str(data.get(key))
        names = [
            "claims.provider_role",
            "claims.observation_setting",
            "claims.record_time",
            "claims.category",
            "claims.topic",
            "claims.source_locator",
        ]
        if data.get("event_time") is not None:
            names.append("claims.event_time")
        evidence = data.get("evidence_ids", [])
        if not isinstance(evidence, list):
            raise _invalid()
        links += len(evidence)
        out.append(
            SrcClaim(
                id=name,
                version=version,
                source_document_id=_str(data.get("source_document_id")),
                source_version=_int(data.get("source_version")),
                source_passage_id=_str(data.get("source_passage_id")),
                text=_str(data.get("text")),
                status=_str(data.get("verification_status", "pending")),
                unmapped=tuple(names),
            )
        )
    return tuple(out), links


def _json_sections(directory: Path, case_id: str) -> tuple[tuple[SrcSection, ...], int]:
    out: list[SrcSection] = []
    sentence_total = 0
    if not directory.is_dir():
        return (), 0
    for template_dir in sorted(p for p in directory.iterdir() if p.is_dir()):
        for name, version, path in _versioned_files(template_dir):
            data = _entity_file(name, version, path, case_id)
            template_id = _str(data.get("template_id"))
            if template_id != template_dir.name:
                raise _invalid()
            status = _str(data.get("status", "draft"))
            gate = _str(data.get("review_gate", "standard"))
            if status not in _SECTION_STATUSES or gate not in _REVIEW_GATES:
                raise _invalid()
            _int(data.get("template_version"))
            claim_ids = data.get("claim_ids", [])
            sentences = data.get("sentences", [])
            if not isinstance(claim_ids, list) or not isinstance(sentences, list):
                raise _invalid()
            sentence_total += len(sentences)
            out.append(
                SrcSection(
                    template_id=template_id,
                    section_id=name,
                    version=version,
                    text=_str(data.get("text")),
                    status=status,
                    updated_at=_str(data.get("updated_at")),
                    unmapped=_section_names(
                        status, len(claim_ids), gate, _opt_str(data.get("reviewer")), len(sentences)
                    ),
                )
            )
    return tuple(out), sentence_total


def _json_staged(directory: Path, case_id: str) -> tuple[SrcStaged, ...]:
    out: list[SrcStaged] = []
    if not directory.is_dir():
        return ()
    for path in sorted(directory.glob("*.json")):
        if path.name.startswith(".") or not path.is_file():
            continue
        data = _object(_load_json(path))
        request_id = _str(data.get("request_id"))
        if path.stem != request_id or _str(data.get("workspace_id")) != case_id:
            raise _invalid()
        refs, has_evidence = _refs(data.get("source_refs"))
        optional = {
            "approval_mode": data.get("approval_mode"),
            "reviewer": data.get("reviewer"),
            "approval_reason": data.get("approval_reason"),
            "prepared_at": data.get("prepared_at"),
            "approved_at": data.get("approved_at"),
            "sent_at": data.get("sent_at"),
        }
        out.append(
            SrcStaged(
                request_id=request_id,
                status=_str(data.get("status")),
                destination=_str(data.get("provider_base_url")),
                envelope=_canonical_envelope(data.get("envelope")),
                refs=refs,
                unmapped=_staged_names(
                    optional, _json_len(data.get("identifier_categories")), has_evidence
                ),
            )
        )
    return tuple(out)
