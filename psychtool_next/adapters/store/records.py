"""Plain records exchanged with :class:`CaseStore`.

Frozen dataclasses owned by the adapter. They hold plain fields only; the
section rules (edit clears approval, approve needs a saved state) live in the
domain and are not applied here.

``New*`` classes are inputs without a case id (the store takes it as an
argument); the matching ``*Record`` classes are what reads return.
"""

from __future__ import annotations

from dataclasses import dataclass

from psychtool_next.domain.egress import EgressState


@dataclass(frozen=True)
class CaseRecord:
    id: str
    name: str
    created_at: str
    synthetic_confirmed_at: str | None = None


@dataclass(frozen=True)
class MaterialRecord:
    """One version of a material. ``is_current`` marks the newest version of its id."""

    id: str
    case_id: str
    version: int
    kind: str
    text_hash: str
    title: str = ""
    provider: str = ""
    date: str = ""
    is_current: bool = True


@dataclass(frozen=True)
class NewParagraph:
    """Input for one paragraph. ``passage_id`` defaults to ``p001``, ``p002`` ... by position."""

    text: str
    passage_id: str | None = None


@dataclass(frozen=True)
class ParagraphRecord:
    """A stored paragraph. ``index`` starts at 1 and gives the source location."""

    case_id: str
    material_id: str
    version: int
    index: int
    passage_id: str
    text: str


@dataclass(frozen=True)
class ClaimRecord:
    """One version of a claim. ``evidence_ids`` are the evidence rows it cites, sorted."""

    id: str
    case_id: str
    material_id: str
    span: tuple[int, int]
    text: str
    status: str
    version: int = 1
    material_version: int = 1
    passage_id: str | None = None
    provider_role: str = ""
    observation_setting: str = ""
    record_time: str = ""
    event_time: str | None = None
    category: str = ""
    topic: str = ""
    is_current: bool = True
    evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class SectionRecord:
    """One version of a section. ``claim_ids`` are the cited claims in citation order."""

    id: str
    case_id: str
    key: str
    text: str
    saved: bool
    approval: bool
    updated_at: str
    version: int = 1
    template_version: int | None = None
    review_gate: str = "standard"
    reviewer: str | None = None
    is_current: bool = True
    claim_ids: tuple[str, ...] = ()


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
    object_type: str | None = None
    object_id: str | None = None
    content_hash: str | None = None
    destination: str | None = None
    item_count: int | None = None
    value: str | None = None


@dataclass(frozen=True, kw_only=True)
class StagedHistoryRecord:
    """What the Legacy_System kept about a staged request besides what is sent.

    Informational only. ``source_status`` is the legacy status name (for example
    ``approved`` for a request imported as ``prepared``). Only the request's
    ``state`` decides whether it may be sent. ``source_evidence_ids`` pairs each
    source reference name with the evidence ids it cited.
    """

    case_id: str
    request_id: str
    source_status: str
    purpose: str
    data_tier: str
    identifier_categories: tuple[str, ...]
    prepared_at: str
    approval_mode: str | None = None
    reviewer: str | None = None
    approval_reason: str | None = None
    approved_at: str | None = None
    sent_at: str | None = None
    source_evidence_ids: tuple[tuple[str, tuple[str, ...]], ...] = ()


@dataclass(frozen=True, kw_only=True)
class NewEvidence:
    """Fields of one evidence row (a quoted sentence), without its case."""

    id: str
    material_id: str
    material_version: int
    passage_id: str
    span: tuple[int, int]
    quote: str
    suggested_category: str
    category_reason: str
    suggested_role: str
    role_reason: str
    rules_version: str
    category: str | None = None
    role: str | None = None
    suggested_dimension_id: str | None = None
    dim_state_suggested: str | None = None
    dim_reason: str | None = None
    dimension_choice: str | None = None
    dimension_id: str | None = None
    status: str = "active"
    dim_rules_version: str | None = None


@dataclass(frozen=True, kw_only=True)
class EvidenceRecord(NewEvidence):
    case_id: str


@dataclass(frozen=True, kw_only=True)
class NewDimension:
    """One name from the clinician's dimension list, located in a paragraph."""

    id: str
    list_material_id: str
    list_version: int
    passage_id: str
    span: tuple[int, int]
    name: str


@dataclass(frozen=True, kw_only=True)
class DimensionRecord(NewDimension):
    case_id: str


@dataclass(frozen=True)
class NewSentence:
    """One sentence of a section draft with the evidence it cites."""

    id: str
    ordinal: int
    text: str
    state: str
    evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class SentenceRecord:
    case_id: str
    section_id: str
    section_version: int
    id: str
    ordinal: int
    text: str
    state: str
    evidence_ids: tuple[str, ...] = ()
