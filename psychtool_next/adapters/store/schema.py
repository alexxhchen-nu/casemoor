"""Versioned schema and migrations for the SQLite case store.

The version lives in ``PRAGMA user_version``. ``MIGRATIONS`` is an ordered
list; entry ``n`` upgrades a database from version ``n - 1`` to ``n``. Each
step runs in one transaction together with its version bump, so a failed
migration leaves the file at the previous version. A database newer than this
code is refused instead of being opened.

Every table carries ``case_id`` in its primary key. Child tables reference the
parent through composite foreign keys that include ``case_id``, so a row can
never point at another case's row. ``ON DELETE CASCADE`` removes case data
with its case. ``audit_entries`` uses ``RESTRICT`` and is guarded by triggers:
audit history is never deleted or edited, and a case that has audit entries
cannot be deleted.
"""

from __future__ import annotations

import sqlite3

from psychtool_next.adapters.store.errors import SchemaTooNewError

# Literal values here are checked against ``EgressState`` by a test.
_V1: tuple[str, ...] = (
    """
    CREATE TABLE cases (
        id         TEXT PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 64),
        name       TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE materials (
        case_id   TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
        id        TEXT NOT NULL,
        version   INTEGER NOT NULL CHECK (version >= 1),
        kind      TEXT NOT NULL,
        text_hash TEXT NOT NULL,
        PRIMARY KEY (case_id, id)
    )
    """,
    """
    CREATE TABLE claims (
        case_id     TEXT NOT NULL,
        id          TEXT NOT NULL,
        material_id TEXT NOT NULL,
        span_start  INTEGER NOT NULL,
        span_end    INTEGER NOT NULL,
        text        TEXT NOT NULL,
        status      TEXT NOT NULL CHECK (length(status) > 0),
        PRIMARY KEY (case_id, id),
        CHECK (span_start >= 0 AND span_end >= span_start),
        FOREIGN KEY (case_id, material_id)
            REFERENCES materials(case_id, id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE sections (
        case_id    TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
        id         TEXT NOT NULL,
        key        TEXT NOT NULL,
        text       TEXT NOT NULL,
        saved      INTEGER NOT NULL CHECK (saved IN (0, 1)),
        approval   INTEGER NOT NULL CHECK (approval IN (0, 1)),
        updated_at TEXT NOT NULL,
        PRIMARY KEY (case_id, id),
        UNIQUE (case_id, key)
    )
    """,
    """
    CREATE TABLE staged_requests (
        case_id         TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
        id              TEXT NOT NULL,
        content         TEXT NOT NULL,
        content_hash    TEXT NOT NULL,
        destination     TEXT NOT NULL,
        source_versions TEXT NOT NULL,
        state           TEXT NOT NULL CHECK (state IN (
            'drafted', 'prepared', 'approved', 'sending', 'sent', 'uncertain', 'blocked'
        )),
        PRIMARY KEY (case_id, id)
    )
    """,
    """
    CREATE TABLE audit_entries (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        case_id    TEXT NOT NULL REFERENCES cases(id) ON DELETE RESTRICT,
        action     TEXT NOT NULL,
        at         TEXT NOT NULL,
        actor      TEXT NOT NULL,
        prev_hash  TEXT NOT NULL,
        entry_hash TEXT NOT NULL
    )
    """,
    "CREATE INDEX audit_entries_case ON audit_entries (case_id, id)",
    """
    CREATE TRIGGER audit_entries_no_update BEFORE UPDATE ON audit_entries
    BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END
    """,
    """
    CREATE TRIGGER audit_entries_no_delete BEFORE DELETE ON audit_entries
    BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END
    """,
)

MIGRATIONS: tuple[tuple[str, ...], ...] = (_V1,)
SCHEMA_VERSION = len(MIGRATIONS)


def current_version(connection: sqlite3.Connection) -> int:
    row = connection.execute("PRAGMA user_version").fetchone()
    return int(row[0])


def migrate(connection: sqlite3.Connection) -> int:
    """Bring the database to ``SCHEMA_VERSION`` and return the version reached.

    The connection must be in autocommit mode (``isolation_level=None``).
    """
    version = current_version(connection)
    if version > SCHEMA_VERSION:
        raise SchemaTooNewError("database schema is newer than this version of the program")
    for target in range(version + 1, SCHEMA_VERSION + 1):
        connection.execute("BEGIN IMMEDIATE")
        try:
            for statement in MIGRATIONS[target - 1]:
                connection.execute(statement)
            # PRAGMA cannot bind parameters; ``target`` is an int from range().
            connection.execute(f"PRAGMA user_version = {int(target)}")
        except BaseException:
            connection.execute("ROLLBACK")
            raise
        connection.execute("COMMIT")
    return SCHEMA_VERSION
