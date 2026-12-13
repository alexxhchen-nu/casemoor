"""Store errors. Messages are fixed strings and never echo stored content or ids."""

from __future__ import annotations


class StoreError(Exception):
    """Base class for case store errors."""


class InvalidIdentifierError(StoreError):
    """A case id or audit field does not have the allowed shape."""


class CaseNotFoundError(StoreError):
    """The case does not exist."""


class RecordNotFoundError(StoreError):
    """No such row inside the given case (a row in another case counts as absent)."""


class StoreConflictError(StoreError):
    """A uniqueness or reference constraint rejected the write."""


class SchemaTooNewError(StoreError):
    """The database was written by a newer schema version."""


class NotACaseStoreError(StoreError):
    """The file is not a psychtool_next case store (for example a legacy database)."""
