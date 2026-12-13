"""Plain, read-only view of a legacy workspace, independent of where it was read from.

``unmapped`` on a row lists legacy fields that carry a value on that row and
have no place in the new schema. The importer aborts when any row has one
(R5.10), so the names here are closed identifiers, never content.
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
    title: str
    provider: str
    date: str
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
    provider_role: str = ""
    observation_setting: str = ""
    record_time: str = ""
    event_time: str | None = None
    category: str = ""
    topic: str = ""
    evidence_ids: tuple[str, ...] = ()
    unmapped: tuple[str, ...] = ()


@dataclass(frozen=True)
class SrcSentence:
    id: str
    ordinal: int
    text: str
    state: str
    evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class SrcSection:
    template_id: str
    section_id: str
    version: int
    text: str
    status: str
    updated_at: str
    template_version: int
    review_gate: str = "standard"
    reviewer: str | None = None
    claim_ids: tuple[str, ...] = ()
    sentences: tuple[SrcSentence, ...] = ()
    unmapped: tuple[str, ...] = ()


@dataclass(frozen=True)
class SrcEvidence:
    id: str
    material_id: str
    material_version: int
    passage_id: str
    start: int
    end: int
    quote: str
    status: str
    suggested_category: str = "uncategorized"
    category_reason: str = ""
    suggested_role: str = "to_confirm"
    role_reason: str = ""
    rules_version: str = "legacy_json"
    category: str | None = None
    role: str | None = None
    suggested_dimension_id: str | None = None
    dim_state_suggested: str | None = None
    dim_reason: str | None = None
    dimension_choice: str | None = None
    dimension_id: str | None = None
    dim_rules_version: str | None = None
    unmapped: tuple[str, ...] = ()


@dataclass(frozen=True)
class SrcDimension:
    id: str
    list_material_id: str
    list_version: int
    passage_id: str
    start: int
    end: int
    name: str


@dataclass(frozen=True)
class SrcStaged:
    request_id: str
    status: str
    destination: str
    envelope: str  # canonical JSON text of the outbound envelope
    refs: tuple[tuple[str, str, int, tuple[str, ...]], ...]  # (kind, id, version, evidence ids)
    purpose: str = ""
    data_tier: str = "synthetic"
    identifier_categories: tuple[str, ...] = ()
    approval_mode: str | None = None
    reviewer: str | None = None
    approval_reason: str | None = None
    prepared_at: str = ""
    approved_at: str | None = None
    sent_at: str | None = None
    unmapped: tuple[str, ...] = ()


@dataclass(frozen=True)
class SrcAudit:
    action: str
    ts: str
    object_type: str | None = None
    object_id: str | None = None
    content_hash: str | None = None
    destination: str | None = None
    item_count: int | None = None
    value: str | None = None
    unmapped: tuple[str, ...] = ()


@dataclass(frozen=True)
class SrcCase:
    case_id: str
    created_at: str
    synthetic_confirmed_at: str | None = None
    known_names: tuple[str, ...] = ()
    materials: tuple[SrcMaterial, ...] = ()
    evidence: tuple[SrcEvidence, ...] = ()
    dimensions: tuple[SrcDimension, ...] = ()
    claims: tuple[SrcClaim, ...] = ()
    sections: tuple[SrcSection, ...] = ()
    staged: tuple[SrcStaged, ...] = ()
    audit: tuple[SrcAudit, ...] = ()
    # Rows read but deliberately not copied: (name, count), e.g. reversible masking maps.
    not_copied: tuple[tuple[str, int], ...] = field(default=())
    # Fields carrying a value that have no place at case level (names from ``UNPLACED_FIELDS``).
    unmapped: tuple[str, ...] = ()


@dataclass(frozen=True)
class SrcBundle:
    kind: str  # "sqlite" or "json"
    cases: tuple[SrcCase, ...] = ()
    unattached_audit_rows: int = 0
