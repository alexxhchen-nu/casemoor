"""Plain, read-only view of a legacy workspace, independent of where it was read from.

``unmapped`` on a row lists legacy fields that carry a value on that row and
have no place in the new schema. The importer turns them into report counts.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Legacy SQLite ``PRAGMA user_version`` this reader understands.
LEGACY_SCHEMA_VERSION = 9


@dataclass(frozen=True)
class SrcMaterial:
    id: str
    version: int
    kind: str
    passages: tuple[tuple[str, str], ...]  # (passage id, text) in position order
    unmapped: tuple[str, ...] = ()


@dataclass(frozen=True)
class SrcClaim:
    id: str
    version: int
    source_document_id: str
    source_version: int
    source_passage_id: str
    text: str
    status: str
    unmapped: tuple[str, ...] = ()


@dataclass(frozen=True)
class SrcSection:
    template_id: str
    section_id: str
    version: int
    text: str
    status: str
    updated_at: str
    unmapped: tuple[str, ...] = ()


@dataclass(frozen=True)
class SrcStaged:
    request_id: str
    status: str
    destination: str
    envelope: str  # canonical JSON text of the outbound envelope
    refs: tuple[tuple[str, str, int], ...]  # (kind, id, version)
    unmapped: tuple[str, ...] = ()


@dataclass(frozen=True)
class SrcAudit:
    action: str
    ts: str
    unmapped: tuple[str, ...] = ()


@dataclass(frozen=True)
class SrcCase:
    case_id: str
    created_at: str
    materials: tuple[SrcMaterial, ...] = ()
    claims: tuple[SrcClaim, ...] = ()
    sections: tuple[SrcSection, ...] = ()
    staged: tuple[SrcStaged, ...] = ()
    audit: tuple[SrcAudit, ...] = ()
    # Whole-table counts the importer does not read: (field name, row count).
    unmapped: tuple[tuple[str, int], ...] = field(default=())


@dataclass(frozen=True)
class SrcBundle:
    kind: str  # "sqlite" or "json"
    cases: tuple[SrcCase, ...] = ()
    unattached_audit_rows: int = 0
