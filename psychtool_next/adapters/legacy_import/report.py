"""Import report and error type for the legacy importer (R5.6).

Everything here is counts and field names. No text content from a legacy
workspace ever enters a report or an error message.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

ENTITIES: tuple[str, ...] = (
    "cases",
    "materials",
    "claims",
    "sections",
    "staged_requests",
    "audit_entries",
)


@dataclass(frozen=True)
class UnmappedItem:
    """A legacy field the new schema has no place for, with how many rows carried it."""

    field: str
    count: int
    note: str


@dataclass(frozen=True)
class ImportReport:
    """What one import run read, wrote and could not map.

    ``read`` counts every legacy row considered, including older versions of
    a versioned row and audit rows not tied to an imported case. ``written``
    counts rows that this run added to the new store. ``unmapped`` explains
    each gap: rows that were read but not written, and fields dropped from
    rows that were written. ``already_present`` lists case ids that were in
    the store with identical content, so nothing was written for them.
    """

    source_kind: str
    read: Mapping[str, int]
    written: Mapping[str, int]
    unmapped: tuple[UnmappedItem, ...] = ()
    already_present: tuple[str, ...] = ()
    aborted_reason: str | None = None
    notes: tuple[str, ...] = field(default=())


class LegacyImportError(Exception):
    """The import was aborted and nothing was written.

    The message is a fixed string built from ``reason`` only. ``report`` shows
    the counts read before the abort and zero rows written.
    """

    def __init__(self, reason: str, report: ImportReport) -> None:
        self.reason = reason
        self.report = report
        super().__init__(f"legacy import aborted: {reason}")


class SourceError(Exception):
    """Internal: the legacy source could not be read or is not acceptable."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)
