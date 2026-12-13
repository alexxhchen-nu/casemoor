"""Import report and error type for the legacy importer (R5.6, R5.9, R5.10).

Everything here is counts and field names. No text content from a legacy
workspace ever enters a report or an error message. A field name is always one
of the schema identifiers in ``UNPLACED_FIELDS``; a name found in a legacy file
is never echoed.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

ENTITIES: tuple[str, ...] = (
    "cases",
    "known_names",
    "materials",
    "paragraphs",
    "evidence",
    "dimensions",
    "claims",
    "claim_evidence_links",
    "sections",
    "section_claim_links",
    "sentences",
    "sentence_evidence_links",
    "staged_requests",
    "audit_entries",
)

# The only field names an abort may carry. Each is a legacy field (or a legacy
# directory) that has a value in the source but no place in the case store.
UNPLACED_FIELDS: frozenset[str] = frozenset(
    {
        "staged_requests.send_lock_owner",
        "staged_requests.transition_lock_owner",
        "drafts",
        "reviews",
        "sections.claim_ids",
        "claim_evidence_links",
        "sentence_evidence_links",
        "meta.unrecognized_field",
        "materials.unrecognized_field",
        "evidence.unrecognized_field",
        "claims.unrecognized_field",
        "sections.unrecognized_field",
        "sentences.unrecognized_field",
        "staged_requests.unrecognized_field",
        "source.unrecognized_field",
    }
)


@dataclass(frozen=True)
class UnmappedItem:
    """Legacy rows that were read and deliberately not copied, with how many and why."""

    field: str
    count: int
    note: str


@dataclass(frozen=True)
class ImportReport:
    """What one import run read and wrote.

    ``read`` counts every legacy row considered; ``written`` counts rows that
    this run added to the new store. For each mapped entity the two are equal.
    The only difference is ``audit_entries``, where audit rows tied to no
    imported case are read but cannot be stored, and ``unmapped`` says so.
    ``unmapped`` lists rows read and deliberately not copied (reversible
    masking maps, audit rows with no case). ``downgraded_to_prepared`` counts
    legacy ``approved`` requests imported as ``prepared`` so a person approves
    them again. ``merged_states`` counts rows whose legacy value has no state
    of its own in the new schema. ``already_present`` lists case ids that were
    in the store with identical content, so nothing was written for them.
    """

    source_kind: str
    read: Mapping[str, int]
    written: Mapping[str, int]
    unmapped: tuple[UnmappedItem, ...] = ()
    already_present: tuple[str, ...] = ()
    downgraded_to_prepared: int = 0
    merged_states: Mapping[str, int] = field(default_factory=dict)
    aborted_reason: str | None = None
    aborted_field: str | None = None
    notes: tuple[str, ...] = field(default=())


class LegacyImportError(Exception):
    """The import was aborted and nothing was written.

    The message is a fixed string built from ``reason`` and, when a legacy field
    has no place in the store, that field's schema name (``field``). ``report``
    shows the counts read before the abort and zero rows written.
    """

    def __init__(self, reason: str, report: ImportReport, field: str | None = None) -> None:
        self.reason = reason
        self.report = report
        self.field = field
        suffix = "" if field is None else f" (field: {field})"
        super().__init__(f"legacy import aborted: {reason}{suffix}")


class SourceError(Exception):
    """Internal: the legacy source could not be read or is not acceptable."""

    def __init__(self, reason: str, field: str | None = None) -> None:
        self.reason = reason
        self.field = field
        super().__init__(reason)
