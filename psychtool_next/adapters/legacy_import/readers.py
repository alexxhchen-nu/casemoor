"""Read-only readers for the two legacy layouts.

- ``read_sqlite`` opens the legacy SQLite file in URI ``mode=ro`` and runs
  fixed SELECT statements. No value is formatted into SQL text.
- ``read_json_workspace`` reads the ADR 0005 JSON workspace directory with
  plain file reads.

Neither reader imports the legacy ``psychtool`` package. Errors are
``SourceError`` with a fixed reason code and never carry file content.

Fields with no place in the case store are reported by name on the row that
carries them (``unmapped``). The names come from a closed list
(``UNPLACED_FIELDS``); a key found in a JSON file is never echoed, it is
reported as ``<entity>.unrecognized_field``.

Rows that hold local reversible redaction maps (``material_token_maps``) are
only counted, never read.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Collection
from pathlib import Path
from typing import Any

from psychtool_next.adapters.legacy_import.report import SourceError
from psychtool_next.adapters.legacy_import.source import (
    LEGACY_SCHEMA_VERSION,
    SrcAudit,
    SrcBundle,
    SrcCase,
    SrcClaim,
    SrcDimension,
    SrcEvidence,
    SrcMaterial,
    SrcSection,
    SrcSentence,
    SrcStaged,
)

_VERSIONED_FILE = re.compile(r"^(.+)\.v(\d+)\.json$")
_SECTION_STATUSES = frozenset({"empty", "draft", "needs_review", "approved"})
_REVIEW_GATES = frozenset({"standard", "licensed_clinician"})

_META_KEYS = frozenset({"case_id", "data_tier", "created_at"})
_MATERIAL_KEYS = frozenset(
    {"id", "case_id", "version", "title", "provider", "date", "passages", "kind"}
)
_PASSAGE_KEYS = frozenset({"id", "text"})
_EVIDENCE_KEYS = frozenset(
    {
        "evidence_id",
        "material_id",
        "material_version",
        "passage_id",
        "start",
        "end",
        "quote",
        "status",
    }
)
_CLAIM_KEYS = frozenset(
    {
        "id",
        "case_id",
        "version",
        "source_document_id",
        "source_version",
        "source_passage_id",
        "provider_role",
        "observation_setting",
        "record_time",
        "event_time",
        "category",
        "topic",
        "text",
        "verification_status",
        "evidence_ids",
    }
)
_SECTION_KEYS = frozenset(
    {
        "section_id",
        "template_id",
        "template_version",
        "case_id",
        "version",
        "text",
        "claim_ids",
        "status",
        "review_gate",
        "reviewer",
        "updated_at",
        "sentences",
    }
)
_SENTENCE_KEYS = frozenset({"sentence_id", "ordinal", "text", "evidence_ids", "state"})
_STAGED_KEYS = frozenset(
    {
        "request_id",
        "workspace_id",
        "purpose",
        "data_tier",
        "provider_base_url",
        "envelope",
        "source_refs",
        "identifier_categories",
        "content_hash",
        "status",
        "approval_mode",
        "reviewer",
        "approval_reason",
        "prepared_at",
        "approved_at",
        "sent_at",
    }
)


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


def _opt_int(value: Any) -> int | None:
    return None if value is None else _int(value)


def _str_list(value: Any) -> tuple[str, ...]:
    """A JSON list of strings (given as text or as a list); ``None`` is empty."""
    try:
        parsed = json.loads(value) if isinstance(value, str) else value
    except ValueError:
        raise _invalid() from None
    if parsed is None:
        return ()
    if not isinstance(parsed, list):
        raise _invalid()
    return tuple(_str(item) for item in parsed)


def _canonical_envelope(raw: Any) -> str:
    """Canonical JSON text of an envelope given as a JSON string or an object."""
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
        return json.dumps(parsed, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        raise _invalid() from None


def _refs(raw: Any) -> tuple[tuple[str, str, int, tuple[str, ...]], ...]:
    """Source refs as (kind, id, version, evidence ids)."""
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        raise _invalid() from None
    if not isinstance(parsed, list):
        raise _invalid()
    refs: list[tuple[str, str, int, tuple[str, ...]]] = []
    for ref in parsed:
        if not isinstance(ref, dict):
            raise _invalid()
        refs.append(
            (
                _str(ref.get("kind")),
                _str(ref.get("id")),
                _int(ref.get("version")),
                _str_list(ref.get("evidence_ids")),
            )
        )
    return tuple(refs)


def _check_tier(tier: Any) -> None:
    if _str(tier) != "synthetic":
        raise SourceError("source_not_synthetic")


def _extras(data: dict[str, Any], allowed: Collection[str], entity: str) -> tuple[str, ...]:
    """``<entity>.unrecognized_field`` when a file holds a key the schema has no place for."""
    return (f"{entity}.unrecognized_field",) if set(data) - set(allowed) else ()


def _lock_names(send_lock: Any, transition_lock: Any) -> tuple[str, ...]:
    names: list[str] = []
    if send_lock is not None:
        names.append("staged_requests.send_lock_owner")
    if transition_lock is not None:
        names.append("staged_requests.transition_lock_owner")
    return tuple(names)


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
        audit_by_case[cid].append(
            SrcAudit(
                action=_str(row[2]),
                ts=_str(row[1]),
                object_type=_opt_str(row[3]),
                object_id=_opt_str(row[4]),
                content_hash=_opt_str(row[5]),
                destination=_opt_str(row[6]),
                item_count=_opt_int(row[7]),
                value=_opt_str(row[8]),
            )
        )

    cases: list[SrcCase] = []
    for row in case_rows:
        cid = _str(row[0])
        maps = _scalar(conn, "SELECT COUNT(*) FROM material_token_maps WHERE case_id = ?", (cid,))
        names = conn.execute(
            "SELECT name FROM known_names WHERE case_id = ? ORDER BY name", (cid,)
        ).fetchall()
        cases.append(
            SrcCase(
                case_id=cid,
                created_at=_str(row[2]),
                synthetic_confirmed_at=_opt_str(row[3]),
                known_names=tuple(_str(n[0]) for n in names),
                materials=_sqlite_materials(conn, cid),
                evidence=_sqlite_evidence(conn, cid),
                dimensions=_sqlite_dimensions(conn, cid),
                claims=_sqlite_claims(conn, cid),
                sections=_sqlite_sections(conn, cid),
                staged=_sqlite_staged(conn, cid),
                audit=tuple(audit_by_case[cid]),
                not_copied=(("material_token_maps", maps),) if maps else (),
            )
        )
    return SrcBundle(kind="sqlite", cases=tuple(cases), unattached_audit_rows=unattached)


def _sqlite_materials(conn: sqlite3.Connection, cid: str) -> tuple[SrcMaterial, ...]:
    out: list[SrcMaterial] = []
    rows = conn.execute(
        "SELECT material_id, version, kind, title, provider, date FROM materials"
        " WHERE case_id = ? ORDER BY material_id, version",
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
                title=_str(row[3]),
                provider=_str(row[4]),
                date=_str(row[5]),
                passages=tuple((_str(p[0]), _str(p[1])) for p in passages),
            )
        )
    return tuple(out)


def _sqlite_evidence(conn: sqlite3.Connection, cid: str) -> tuple[SrcEvidence, ...]:
    rows = conn.execute(
        'SELECT evidence_id, material_id, material_version, passage_id, "start", "end", quote,'
        " suggested_category, category_reason, suggested_role, role_reason, category, role,"
        " suggested_dimension_id, dim_state_suggested, dim_reason, dimension_choice,"
        " dimension_id, status, rules_version, dim_rules_version FROM evidence"
        " WHERE case_id = ? ORDER BY evidence_id",
        (cid,),
    ).fetchall()
    return tuple(
        SrcEvidence(
            id=_str(r[0]),
            material_id=_str(r[1]),
            material_version=_int(r[2]),
            passage_id=_str(r[3]),
            start=_int(r[4]),
            end=_int(r[5]),
            quote=_str(r[6]),
            suggested_category=_str(r[7]),
            category_reason=_str(r[8]),
            suggested_role=_str(r[9]),
            role_reason=_str(r[10]),
            category=_opt_str(r[11]),
            role=_opt_str(r[12]),
            suggested_dimension_id=_opt_str(r[13]),
            dim_state_suggested=_opt_str(r[14]),
            dim_reason=_opt_str(r[15]),
            dimension_choice=_opt_str(r[16]),
            dimension_id=_opt_str(r[17]),
            status=_str(r[18]),
            rules_version=_str(r[19]),
            dim_rules_version=_opt_str(r[20]),
        )
        for r in rows
    )


def _sqlite_dimensions(conn: sqlite3.Connection, cid: str) -> tuple[SrcDimension, ...]:
    rows = conn.execute(
        'SELECT dimension_id, list_material_id, list_version, passage_id, "start", "end", name'
        " FROM dimensions WHERE case_id = ? ORDER BY dimension_id",
        (cid,),
    ).fetchall()
    return tuple(
        SrcDimension(
            id=_str(r[0]),
            list_material_id=_str(r[1]),
            list_version=_int(r[2]),
            passage_id=_str(r[3]),
            start=_int(r[4]),
            end=_int(r[5]),
            name=_str(r[6]),
        )
        for r in rows
    )


def _sqlite_claims(conn: sqlite3.Connection, cid: str) -> tuple[SrcClaim, ...]:
    links: dict[tuple[str, int], list[str]] = {}
    for claim_id, version, evidence_id in conn.execute(
        "SELECT claim_id, version, evidence_id FROM claim_evidence WHERE case_id = ?"
        " ORDER BY evidence_id",
        (cid,),
    ):
        links.setdefault((_str(claim_id), _int(version)), []).append(_str(evidence_id))
    rows = conn.execute(
        "SELECT claim_id, version, source_document_id, source_version, source_passage_id,"
        " event_time, text, verification_status, provider_role, observation_setting,"
        " record_time, category, topic FROM claims WHERE case_id = ?"
        " ORDER BY claim_id, version",
        (cid,),
    ).fetchall()
    return tuple(
        SrcClaim(
            id=_str(r[0]),
            version=_int(r[1]),
            source_document_id=_str(r[2]),
            source_version=_int(r[3]),
            source_passage_id=_str(r[4]),
            event_time=_opt_str(r[5]),
            text=_str(r[6]),
            status=_str(r[7]),
            provider_role=_str(r[8]),
            observation_setting=_str(r[9]),
            record_time=_str(r[10]),
            category=_str(r[11]),
            topic=_str(r[12]),
            evidence_ids=tuple(links.get((_str(r[0]), _int(r[1])), ())),
        )
        for r in rows
    )


def _sqlite_sentences(
    conn: sqlite3.Connection, cid: str, template_id: str, section_id: str, version: int
) -> tuple[SrcSentence, ...]:
    scope = (cid, template_id, section_id, version)
    links: dict[str, list[str]] = {}
    for sentence_id, evidence_id in conn.execute(
        "SELECT sentence_id, evidence_id FROM sentence_evidence"
        " WHERE case_id = ? AND template_id = ? AND section_id = ? AND version = ?"
        " ORDER BY evidence_id",
        scope,
    ):
        links.setdefault(_str(sentence_id), []).append(_str(evidence_id))
    rows = conn.execute(
        "SELECT sentence_id, ordinal, text, state FROM section_sentences"
        " WHERE case_id = ? AND template_id = ? AND section_id = ? AND version = ?"
        " ORDER BY ordinal",
        scope,
    ).fetchall()
    return tuple(
        SrcSentence(
            id=_str(r[0]),
            ordinal=_int(r[1]),
            text=_str(r[2]),
            state=_str(r[3]),
            evidence_ids=tuple(links.get(_str(r[0]), ())),
        )
        for r in rows
    )


def _sqlite_sections(conn: sqlite3.Connection, cid: str) -> tuple[SrcSection, ...]:
    out: list[SrcSection] = []
    rows = conn.execute(
        "SELECT template_id, section_id, version, text, claim_ids, status, review_gate,"
        " reviewer, updated_at, template_version FROM sections WHERE case_id = ?"
        " ORDER BY template_id, section_id, version",
        (cid,),
    ).fetchall()
    for row in rows:
        status = _str(row[5])
        gate = _str(row[6])
        if status not in _SECTION_STATUSES or gate not in _REVIEW_GATES:
            raise _invalid()
        template_id, section_id, version = _str(row[0]), _str(row[1]), _int(row[2])
        out.append(
            SrcSection(
                template_id=template_id,
                section_id=section_id,
                version=version,
                text=_str(row[3]),
                claim_ids=_str_list(row[4]),
                status=status,
                review_gate=gate,
                reviewer=_opt_str(row[7]),
                updated_at=_str(row[8]),
                template_version=_int(row[9]),
                sentences=_sqlite_sentences(conn, cid, template_id, section_id, version),
            )
        )
    return tuple(out)


def _sqlite_staged(conn: sqlite3.Connection, cid: str) -> tuple[SrcStaged, ...]:
    out: list[SrcStaged] = []
    rows = conn.execute(
        "SELECT request_id, provider_base_url, envelope, source_refs, identifier_categories,"
        " status, approval_mode, reviewer, approval_reason, prepared_at, approved_at, sent_at,"
        " send_lock_owner, transition_lock_owner, purpose, data_tier FROM egress_requests"
        " WHERE case_id = ? ORDER BY request_id",
        (cid,),
    ).fetchall()
    for row in rows:
        out.append(
            SrcStaged(
                request_id=_str(row[0]),
                status=_str(row[5]),
                destination=_str(row[1]),
                envelope=_canonical_envelope(row[2]),
                refs=_refs(row[3]),
                purpose=_str(row[14]),
                data_tier=_str(row[15]),
                identifier_categories=_str_list(row[4]),
                approval_mode=_opt_str(row[6]),
                reviewer=_opt_str(row[7]),
                approval_reason=_opt_str(row[8]),
                prepared_at=_str(row[9]),
                approved_at=_opt_str(row[10]),
                sent_at=_opt_str(row[11]),
                unmapped=_lock_names(row[12], row[13]),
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


def _holds_files(directory: Path) -> bool:
    """True when a legacy directory this importer has no place for contains any file."""
    if not directory.is_dir():
        return False
    return any(p.is_file() and not p.name.startswith(".") for p in directory.rglob("*"))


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
    known_names: tuple[str, ...] = ()
    if names_path.is_file():
        known_names = _str_list(_load_json(names_path))

    case_unmapped = list(_extras(meta, _META_KEYS, "meta"))
    for directory in ("drafts", "reviews"):
        if _holds_files(root / directory):
            case_unmapped.append(directory)

    case = SrcCase(
        case_id=case_id,
        created_at=created_at,
        known_names=known_names,
        materials=_json_materials(root / "materials", case_id),
        evidence=_json_evidence(root / "evidence"),
        claims=_json_claims(root / "claims", case_id),
        sections=_json_sections(root / "sections", case_id),
        staged=_json_staged(root / "egress", case_id),
        unmapped=tuple(case_unmapped),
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
        unmapped = list(_extras(data, _MATERIAL_KEYS, "materials"))
        for item in raw_passages:
            entry = _object(item)
            unmapped += _extras(entry, _PASSAGE_KEYS, "materials")
            passages.append((_str(entry.get("id")), _str(entry.get("text"))))
        out.append(
            SrcMaterial(
                id=name,
                version=version,
                kind=_str(data.get("kind", "case")),
                title=_str(data.get("title")),
                provider=_str(data.get("provider")),
                date=_str(data.get("date")),
                passages=tuple(passages),
                unmapped=tuple(unmapped),
            )
        )
    return tuple(out)


def _json_evidence(directory: Path) -> tuple[SrcEvidence, ...]:
    """Evidence rows of the JSON workspace. Fields only the SQLite store held keep defaults."""
    out: list[SrcEvidence] = []
    for _, _, path in _versioned_files(directory):
        raw = _load_json(path)
        if not isinstance(raw, list):
            raise _invalid()
        for item in raw:
            row = _object(item)
            out.append(
                SrcEvidence(
                    id=_str(row.get("evidence_id")),
                    material_id=_str(row.get("material_id")),
                    material_version=_int(row.get("material_version")),
                    passage_id=_str(row.get("passage_id")),
                    start=_int(row.get("start")),
                    end=_int(row.get("end")),
                    quote=_str(row.get("quote")),
                    status=_str(row.get("status")),
                    unmapped=_extras(row, _EVIDENCE_KEYS, "evidence"),
                )
            )
    return tuple(out)


def _json_claims(directory: Path, case_id: str) -> tuple[SrcClaim, ...]:
    out: list[SrcClaim] = []
    for name, version, path in _versioned_files(directory):
        data = _entity_file(name, version, path, case_id)
        event_time = _opt_str(data.get("event_time"))
        out.append(
            SrcClaim(
                id=name,
                version=version,
                source_document_id=_str(data.get("source_document_id")),
                source_version=_int(data.get("source_version")),
                source_passage_id=_str(data.get("source_passage_id")),
                text=_str(data.get("text")),
                status=_str(data.get("verification_status", "pending")),
                provider_role=_str(data.get("provider_role")),
                observation_setting=_str(data.get("observation_setting")),
                record_time=_str(data.get("record_time")),
                event_time=event_time,
                category=_str(data.get("category")),
                topic=_str(data.get("topic")),
                evidence_ids=_str_list(data.get("evidence_ids", [])),
                unmapped=_extras(data, _CLAIM_KEYS, "claims"),
            )
        )
    return tuple(out)


def _json_sentences(raw: Any) -> tuple[tuple[SrcSentence, ...], tuple[str, ...]]:
    if not isinstance(raw, list):
        raise _invalid()
    sentences: list[SrcSentence] = []
    unmapped: list[str] = []
    for item in raw:
        entry = _object(item)
        unmapped += _extras(entry, _SENTENCE_KEYS, "sentences")
        sentences.append(
            SrcSentence(
                id=_str(entry.get("sentence_id")),
                ordinal=_int(entry.get("ordinal")),
                text=_str(entry.get("text")),
                state=_str(entry.get("state", "needs_review")),
                evidence_ids=_str_list(entry.get("evidence_ids", [])),
            )
        )
    return tuple(sentences), tuple(unmapped)


def _json_sections(directory: Path, case_id: str) -> tuple[SrcSection, ...]:
    out: list[SrcSection] = []
    if not directory.is_dir():
        return ()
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
            sentences, sentence_unmapped = _json_sentences(data.get("sentences", []))
            out.append(
                SrcSection(
                    template_id=template_id,
                    section_id=name,
                    version=version,
                    text=_str(data.get("text")),
                    status=status,
                    updated_at=_str(data.get("updated_at")),
                    template_version=_int(data.get("template_version")),
                    review_gate=gate,
                    reviewer=_opt_str(data.get("reviewer")),
                    claim_ids=_str_list(data.get("claim_ids", [])),
                    sentences=sentences,
                    unmapped=sentence_unmapped + _extras(data, _SECTION_KEYS, "sections"),
                )
            )
    return tuple(out)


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
        out.append(
            SrcStaged(
                request_id=request_id,
                status=_str(data.get("status")),
                destination=_str(data.get("provider_base_url")),
                envelope=_canonical_envelope(data.get("envelope")),
                refs=_refs(data.get("source_refs")),
                purpose=_str(data.get("purpose")),
                data_tier=_str(data.get("data_tier")),
                identifier_categories=_str_list(data.get("identifier_categories")),
                approval_mode=_opt_str(data.get("approval_mode")),
                reviewer=_opt_str(data.get("reviewer")),
                approval_reason=_opt_str(data.get("approval_reason")),
                prepared_at=_str(data.get("prepared_at")),
                approved_at=_opt_str(data.get("approved_at")),
                sent_at=_opt_str(data.get("sent_at")),
                unmapped=_extras(data, _STAGED_KEYS, "staged_requests"),
            )
        )
    return tuple(out)
