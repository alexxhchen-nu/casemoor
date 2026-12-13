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

Version 2 adds the tables and columns listed above ``_V2``, including the case,
known-name, audit-object and request-history fields the legacy importer needs. Migrating a v1 file
rebuilds three tables, so it runs with foreign keys off and verifies them before
the transaction commits.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from casemoor.adapters.store.errors import NotACaseStoreError, SchemaTooNewError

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

# Value lists copied from ADR 0015 (categories, roles) and ADR 0017/legacy v8 (sentence state).
_CATEGORIES = (
    "'family_history', 'medical_history', 'test_results', 'behavioral_observations',"
    " 'development_school', 'daily_living', 'other', 'uncategorized'"
)
_ROLES = "'school', 'caregiver', 'medical_record', 'clinician', 'client', 'to_confirm'"

# v2 keeps every legacy field the importer used to report as unmapped (material
# metadata and paragraph text, claim attribution and category, evidence and its
# links, sentences, dimensions, section cited claims and review fields, prior
# versions). Materials, claims and sections are rebuilt with a version in the
# key and an ``is_current`` marker; at most one version per id is current.
# Version rows are never deleted by the store. Every reference carries
# ``case_id``, so a row cannot point into another case.
#
# The rebuilt tables are created under a ``_new`` name, filled from v1, and the
# old tables are dropped and the new ones renamed. ``migrate`` runs this with
# foreign keys off (the documented SQLite procedure) and checks them before
# commit.
_V2: tuple[str, ...] = (
    """
    CREATE TABLE materials_new (
        case_id    TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
        id         TEXT NOT NULL,
        version    INTEGER NOT NULL CHECK (version >= 1),
        kind       TEXT NOT NULL,
        text_hash  TEXT NOT NULL,
        title      TEXT NOT NULL DEFAULT '',
        provider   TEXT NOT NULL DEFAULT '',
        date       TEXT NOT NULL DEFAULT '',
        is_current INTEGER NOT NULL DEFAULT 1 CHECK (is_current IN (0, 1)),
        PRIMARY KEY (case_id, id, version)
    )
    """,
    """
    INSERT INTO materials_new (case_id, id, version, kind, text_hash)
    SELECT case_id, id, version, kind, text_hash FROM materials
    """,
    """
    CREATE TABLE claims_new (
        case_id             TEXT NOT NULL,
        id                  TEXT NOT NULL,
        version             INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
        material_id         TEXT NOT NULL,
        material_version    INTEGER NOT NULL,
        passage_id          TEXT,
        span_start          INTEGER NOT NULL,
        span_end            INTEGER NOT NULL,
        text                TEXT NOT NULL,
        status              TEXT NOT NULL CHECK (length(status) > 0),
        provider_role       TEXT NOT NULL DEFAULT '',
        observation_setting TEXT NOT NULL DEFAULT '',
        record_time         TEXT NOT NULL DEFAULT '',
        event_time          TEXT,
        category            TEXT NOT NULL DEFAULT '',
        topic               TEXT NOT NULL DEFAULT '',
        is_current          INTEGER NOT NULL DEFAULT 1 CHECK (is_current IN (0, 1)),
        PRIMARY KEY (case_id, id, version),
        CHECK (span_start >= 0 AND span_end >= span_start),
        FOREIGN KEY (case_id, material_id, material_version)
            REFERENCES materials(case_id, id, version) ON DELETE CASCADE,
        FOREIGN KEY (case_id, material_id, material_version, passage_id)
            REFERENCES material_paragraphs(case_id, material_id, version, passage_id)
    )
    """,
    """
    INSERT INTO claims_new
        (case_id, id, material_id, material_version, span_start, span_end, text, status)
    SELECT c.case_id, c.id, c.material_id, m.version, c.span_start, c.span_end, c.text, c.status
    FROM claims c
    JOIN materials m ON m.case_id = c.case_id AND m.id = c.material_id
    """,
    """
    CREATE TABLE sections_new (
        case_id          TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
        id               TEXT NOT NULL,
        version          INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
        key              TEXT NOT NULL,
        text             TEXT NOT NULL,
        saved            INTEGER NOT NULL CHECK (saved IN (0, 1)),
        approval         INTEGER NOT NULL CHECK (approval IN (0, 1)),
        updated_at       TEXT NOT NULL,
        template_version INTEGER,
        review_gate      TEXT NOT NULL DEFAULT 'standard'
            CHECK (review_gate IN ('standard', 'licensed_clinician')),
        reviewer         TEXT,
        is_current       INTEGER NOT NULL DEFAULT 1 CHECK (is_current IN (0, 1)),
        PRIMARY KEY (case_id, id, version)
    )
    """,
    """
    INSERT INTO sections_new (case_id, id, key, text, saved, approval, updated_at)
    SELECT case_id, id, key, text, saved, approval, updated_at FROM sections
    """,
    "DROP TABLE claims",
    "DROP TABLE materials",
    "DROP TABLE sections",
    "ALTER TABLE materials_new RENAME TO materials",
    "ALTER TABLE claims_new RENAME TO claims",
    "ALTER TABLE sections_new RENAME TO sections",
    "CREATE UNIQUE INDEX materials_one_current ON materials (case_id, id) WHERE is_current = 1",
    "CREATE UNIQUE INDEX claims_one_current ON claims (case_id, id) WHERE is_current = 1",
    "CREATE UNIQUE INDEX sections_one_current ON sections (case_id, id) WHERE is_current = 1",
    "CREATE UNIQUE INDEX sections_current_key ON sections (case_id, key) WHERE is_current = 1",
    """
    CREATE TABLE material_paragraphs (
        case_id         TEXT NOT NULL,
        material_id     TEXT NOT NULL,
        version         INTEGER NOT NULL,
        paragraph_index INTEGER NOT NULL CHECK (paragraph_index >= 1),
        passage_id      TEXT NOT NULL,
        text            TEXT NOT NULL,
        PRIMARY KEY (case_id, material_id, version, paragraph_index),
        UNIQUE (case_id, material_id, version, passage_id),
        FOREIGN KEY (case_id, material_id, version)
            REFERENCES materials(case_id, id, version) ON DELETE CASCADE
    )
    """,
    f"""
    CREATE TABLE evidence (
        case_id                TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
        id                     TEXT NOT NULL,
        material_id            TEXT NOT NULL,
        material_version       INTEGER NOT NULL,
        passage_id             TEXT NOT NULL,
        span_start             INTEGER NOT NULL CHECK (span_start >= 0),
        span_end               INTEGER NOT NULL,
        quote                  TEXT NOT NULL,
        suggested_category     TEXT NOT NULL CHECK (suggested_category IN ({_CATEGORIES})),
        category_reason        TEXT NOT NULL,
        suggested_role         TEXT NOT NULL CHECK (suggested_role IN ({_ROLES})),
        role_reason            TEXT NOT NULL,
        category               TEXT CHECK (category IS NULL OR category IN ({_CATEGORIES})),
        role                   TEXT CHECK (role IS NULL OR role IN ({_ROLES})),
        suggested_dimension_id TEXT,
        dim_state_suggested    TEXT CHECK (dim_state_suggested IN ('needs_review', 'none')),
        dim_reason             TEXT,
        dimension_choice       TEXT
            CHECK (dimension_choice IN ('confirmed', 'changed', 'rejected')),
        dimension_id           TEXT,
        status                 TEXT NOT NULL CHECK (status IN ('active', 'superseded')),
        rules_version          TEXT NOT NULL,
        dim_rules_version      TEXT,
        PRIMARY KEY (case_id, id),
        CHECK (span_end > span_start),
        FOREIGN KEY (case_id, material_id, material_version, passage_id)
            REFERENCES material_paragraphs(case_id, material_id, version, passage_id)
    )
    """,
    """
    CREATE TABLE claim_evidence (
        case_id       TEXT NOT NULL,
        claim_id      TEXT NOT NULL,
        claim_version INTEGER NOT NULL,
        evidence_id   TEXT NOT NULL,
        PRIMARY KEY (case_id, claim_id, claim_version, evidence_id),
        FOREIGN KEY (case_id, claim_id, claim_version)
            REFERENCES claims(case_id, id, version) ON DELETE CASCADE,
        FOREIGN KEY (case_id, evidence_id) REFERENCES evidence(case_id, id)
    )
    """,
    # ``dimension_id`` columns on evidence are plain ids with no foreign key: a
    # clinician's choice outlives a list version that dropped the name (ADR 0016).
    """
    CREATE TABLE dimensions (
        case_id          TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
        id               TEXT NOT NULL,
        list_material_id TEXT NOT NULL,
        list_version     INTEGER NOT NULL,
        passage_id       TEXT NOT NULL,
        span_start       INTEGER NOT NULL CHECK (span_start >= 0),
        span_end         INTEGER NOT NULL,
        name             TEXT NOT NULL,
        PRIMARY KEY (case_id, id),
        CHECK (span_end > span_start),
        FOREIGN KEY (case_id, list_material_id, list_version, passage_id)
            REFERENCES material_paragraphs(case_id, material_id, version, passage_id)
    )
    """,
    """
    CREATE TABLE section_claims (
        case_id         TEXT NOT NULL,
        section_id      TEXT NOT NULL,
        section_version INTEGER NOT NULL,
        claim_id        TEXT NOT NULL,
        claim_version   INTEGER NOT NULL,
        ordinal         INTEGER NOT NULL CHECK (ordinal >= 1),
        PRIMARY KEY (case_id, section_id, section_version, claim_id),
        UNIQUE (case_id, section_id, section_version, ordinal),
        FOREIGN KEY (case_id, section_id, section_version)
            REFERENCES sections(case_id, id, version) ON DELETE CASCADE,
        FOREIGN KEY (case_id, claim_id, claim_version) REFERENCES claims(case_id, id, version)
    )
    """,
    """
    CREATE TABLE section_sentences (
        case_id         TEXT NOT NULL,
        section_id      TEXT NOT NULL,
        section_version INTEGER NOT NULL,
        id              TEXT NOT NULL,
        ordinal         INTEGER NOT NULL CHECK (ordinal >= 1),
        text            TEXT NOT NULL,
        state           TEXT NOT NULL
            CHECK (state IN ('needs_review', 'verified', 'unverified', 'my_judgment')),
        PRIMARY KEY (case_id, section_id, section_version, id),
        UNIQUE (case_id, section_id, section_version, ordinal),
        FOREIGN KEY (case_id, section_id, section_version)
            REFERENCES sections(case_id, id, version) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE sentence_evidence (
        case_id         TEXT NOT NULL,
        section_id      TEXT NOT NULL,
        section_version INTEGER NOT NULL,
        sentence_id     TEXT NOT NULL,
        evidence_id     TEXT NOT NULL,
        PRIMARY KEY (case_id, section_id, section_version, sentence_id, evidence_id),
        FOREIGN KEY (case_id, section_id, section_version, sentence_id)
            REFERENCES section_sentences(case_id, section_id, section_version, id)
            ON DELETE CASCADE,
        FOREIGN KEY (case_id, evidence_id) REFERENCES evidence(case_id, id)
    )
    """,
    # Legacy import (task 6.10): the rest of the fields a Legacy_System workspace
    # carries. Known names and the first-upload confirmation belong to the case.
    # Audit rows keep the plain names the legacy log held (object, hash, target,
    # count, picked value); they join the entry hash only when set, so earlier
    # rows hash as before. Request history is kept apart from the live request:
    # only ``staged_requests.state`` governs sending, never these columns.
    "ALTER TABLE cases ADD COLUMN synthetic_confirmed_at TEXT",
    """
    CREATE TABLE known_names (
        case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
        name    TEXT NOT NULL CHECK (length(name) > 0),
        PRIMARY KEY (case_id, name)
    )
    """,
    "ALTER TABLE audit_entries ADD COLUMN object_type TEXT",
    "ALTER TABLE audit_entries ADD COLUMN object_id TEXT",
    "ALTER TABLE audit_entries ADD COLUMN content_hash TEXT",
    "ALTER TABLE audit_entries ADD COLUMN destination TEXT",
    "ALTER TABLE audit_entries ADD COLUMN item_count INTEGER CHECK (item_count >= 0)",
    "ALTER TABLE audit_entries ADD COLUMN value TEXT",
    """
    CREATE TABLE staged_request_history (
        case_id               TEXT NOT NULL,
        request_id            TEXT NOT NULL,
        source_status         TEXT NOT NULL CHECK (length(source_status) > 0),
        purpose               TEXT NOT NULL,
        data_tier             TEXT NOT NULL,
        identifier_categories TEXT NOT NULL,
        approval_mode         TEXT,
        reviewer              TEXT,
        approval_reason       TEXT,
        prepared_at           TEXT NOT NULL,
        approved_at           TEXT,
        sent_at               TEXT,
        source_evidence_ids   TEXT NOT NULL,
        PRIMARY KEY (case_id, request_id),
        FOREIGN KEY (case_id, request_id)
            REFERENCES staged_requests(case_id, id) ON DELETE CASCADE
    )
    """,
)

MIGRATIONS: tuple[tuple[str, ...], ...] = (_V1, _V2)
SCHEMA_VERSION = len(MIGRATIONS)


# Tables every version of this store has had since version 1. The legacy
# database shares ``cases``, ``materials``, ``claims`` and ``sections`` but has
# ``audit_log`` and ``egress_requests`` where this store has ``audit_entries``
# and ``staged_requests``, so the full set tells the two apart.
_SIGNATURE_TABLES = frozenset(
    {"cases", "materials", "claims", "sections", "staged_requests", "audit_entries"}
)


def read_only_uri(path: str | Path) -> str:
    """A SQLite URI that opens an existing file read-only and writes nothing beside it.

    Even a read-only connection creates ``-shm`` and ``-wal`` files beside a WAL-mode
    database. ``immutable=1`` reads the main file alone and creates nothing, which is
    right unless a non-empty ``-wal`` exists: its pages are part of the content, so then
    the connection is read-only but sees them.
    """
    text = str(path)
    wal = Path(text + "-wal")
    has_wal_content = wal.is_file() and wal.stat().st_size > 0
    return Path(text).resolve().as_uri() + (
        "?mode=ro" if has_wal_content else "?mode=ro&immutable=1"
    )


def check_store_file(path: str | Path) -> None:
    """Refuse a file that is not a casemoor store, before anything writes to it.

    A missing or empty file is a new store and passes. Otherwise the file is read
    through a read-only connection (no journal mode change, no migration) and
    must carry this store's tables and a version from 1 up. A file written by a
    newer version of this store raises ``SchemaTooNewError``. Anything else, a
    legacy database or a foreign SQLite file or a non-SQLite file, raises
    ``NotACaseStoreError``. Neither message echoes file content.
    """
    text = str(path)
    if text == ":memory:" or not os.path.isfile(text) or os.path.getsize(text) == 0:
        return
    try:
        conn = sqlite3.connect(read_only_uri(text), uri=True, timeout=5)
        try:
            version = current_version(conn)
            tables = {
                row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
        finally:
            conn.close()
    except sqlite3.Error:
        raise NotACaseStoreError("file is not a casemoor case store") from None
    if not tables and version == 0:
        return  # an empty SQLite file: nothing of anyone else's to protect
    if not tables >= _SIGNATURE_TABLES or version < 1:
        raise NotACaseStoreError("file is not a casemoor case store")
    if version > SCHEMA_VERSION:
        raise SchemaTooNewError("database schema is newer than this version of the program")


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
    if version == SCHEMA_VERSION:
        return SCHEMA_VERSION
    # Table rebuilds need foreign keys off, and the pragma is a no-op inside a
    # transaction, so it is switched here and restored afterwards.
    keys_were_on = bool(connection.execute("PRAGMA foreign_keys").fetchone()[0])
    if keys_were_on:
        connection.execute("PRAGMA foreign_keys = OFF")
    try:
        for target in range(version + 1, SCHEMA_VERSION + 1):
            connection.execute("BEGIN IMMEDIATE")
            try:
                for statement in MIGRATIONS[target - 1]:
                    connection.execute(statement)
                # PRAGMA cannot bind parameters; ``target`` is an int from range().
                connection.execute(f"PRAGMA user_version = {int(target)}")
                if connection.execute("PRAGMA foreign_key_check").fetchall():
                    raise sqlite3.IntegrityError("foreign key check failed during migration")
            except BaseException:
                connection.execute("ROLLBACK")
                raise
            connection.execute("COMMIT")
    finally:
        if keys_were_on:
            connection.execute("PRAGMA foreign_keys = ON")
    return SCHEMA_VERSION
