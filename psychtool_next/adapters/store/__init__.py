"""SQLite case store adapter (R5.1)."""

from __future__ import annotations

from psychtool_next.adapters.store.case_store import CaseStore
from psychtool_next.adapters.store.errors import (
    CaseNotFoundError,
    InvalidIdentifierError,
    RecordNotFoundError,
    SchemaTooNewError,
    StoreConflictError,
    StoreError,
)
from psychtool_next.adapters.store.records import (
    AuditRecord,
    CaseRecord,
    ClaimRecord,
    DimensionRecord,
    EvidenceRecord,
    MaterialRecord,
    NewDimension,
    NewEvidence,
    NewParagraph,
    NewSentence,
    ParagraphRecord,
    SectionRecord,
    SentenceRecord,
    StagedHistoryRecord,
    StagedRequestRecord,
)
from psychtool_next.adapters.store.schema import SCHEMA_VERSION

__all__ = [
    "SCHEMA_VERSION",
    "AuditRecord",
    "CaseNotFoundError",
    "CaseRecord",
    "CaseStore",
    "ClaimRecord",
    "DimensionRecord",
    "EvidenceRecord",
    "InvalidIdentifierError",
    "MaterialRecord",
    "NewDimension",
    "NewEvidence",
    "NewParagraph",
    "NewSentence",
    "ParagraphRecord",
    "RecordNotFoundError",
    "SchemaTooNewError",
    "SectionRecord",
    "SentenceRecord",
    "StagedHistoryRecord",
    "StagedRequestRecord",
    "StoreConflictError",
    "StoreError",
]
