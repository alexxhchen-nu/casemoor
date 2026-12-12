"""Plain records exchanged with :class:`CaseStore`.

Frozen dataclasses owned by the adapter. They hold plain fields only; the
section rules (edit clears approval, approve needs a saved state) live in the
domain and are not applied here.
"""

from __future__ import annotations

from dataclasses import dataclass

from psychtool_next.domain.egress import EgressState


@dataclass(frozen=True)
class CaseRecord:
    id: str
    name: str
    created_at: str


@dataclass(frozen=True)
class MaterialRecord:
    id: str
    case_id: str
    version: int
    kind: str
    text_hash: str


@dataclass(frozen=True)
class ClaimRecord:
    id: str
    case_id: str
    material_id: str
    span: tuple[int, int]
    text: str
    status: str


@dataclass(frozen=True)
class SectionRecord:
    id: str
    case_id: str
    key: str
    text: str
    saved: bool
    approval: bool
    updated_at: str


@dataclass(frozen=True)
class StagedRequestRecord:
    id: str
    case_id: str
    content: str
    content_hash: str
    destination: str
    source_versions: tuple[tuple[str, int], ...]
    state: EgressState


@dataclass(frozen=True)
class AuditRecord:
    """One append-only audit row. ``prev_hash`` links to the previous row of the same case."""

    id: int
    case_id: str
    action: str
    at: str
    actor: str
    prev_hash: str
    entry_hash: str
