"""SQLite case store adapter (R5.1)."""

from __future__ import annotations

from casemoor.adapters.store.case_store import CaseStore
from casemoor.adapters.store.errors import (
    CaseNotFoundError,
    InvalidIdentifierError,
    NotACaseStoreError,
    RecordNotFoundError,
    SchemaTooNewError,
    StoreConflictError,
    StoreError,
)
from casemoor.adapters.store.location import DEFAULT_DB_PATH, resolve_db_path
from casemoor.adapters.store.records import (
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
from casemoor.adapters.store.schema import SCHEMA_VERSION

__all__ = [
    "DEFAULT_DB_PATH",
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
    "NotACaseStoreError",
    "ParagraphRecord",
    "RecordNotFoundError",
    "SchemaTooNewError",
    "SectionRecord",
    "SentenceRecord",
    "StagedHistoryRecord",
    "StagedRequestRecord",
    "StoreConflictError",
    "StoreError",
    "resolve_db_path",
]
