"""SQLite ``CaseStore`` with the case id in every key (R5.1).

Rules enforced here, not by convention:

- every method takes ``case_id`` and every statement filters on it, so a row of
  another case is never returned or changed, even when its id is guessed;
- the schema repeats ``case_id`` in every primary key and in composite foreign
  keys (see ``schema.py``);
- every value is bound through ``?`` placeholders, no value is formatted into
  SQL text;
- a write runs in one ``BEGIN IMMEDIATE`` transaction;
- the audit log only grows. Each row stores the hash of the previous row of the
  same case, so edits are detectable (``verify_audit_chain``).

Connection defaults: WAL journal, ``synchronous=FULL``, ``foreign_keys=ON`` and a
busy timeout. Error messages are fixed strings and never echo content.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Self

from psychtool_next.adapters.store.errors import (
    CaseNotFoundError,
    InvalidIdentifierError,
    RecordNotFoundError,
    StoreConflictError,
)
from psychtool_next.adapters.store.records import (
    AuditRecord,
    CaseRecord,
    ClaimRecord,
    MaterialRecord,
    SectionRecord,
    StagedRequestRecord,
)
from psychtool_next.adapters.store.schema import migrate
from psychtool_next.domain.egress import EgressState, can_transition
from psychtool_next.domain.egress import content_hash as egress_hash

CASE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
# Audit entries hold names, never free text: no content can enter the log.
_ACTION_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}(\.[a-z][a-z0-9_]{0,31}){1,3}$")
_ACTOR_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")
GENESIS_PREV_HASH = "0" * 64

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def entry_hash(case_id: str, action: str, at: str, actor: str, prev_hash: str) -> str:
    """SHA-256 over the canonical JSON of the audit fields and the previous hash."""
    canonical = json.dumps(
        {"case_id": case_id, "action": action, "at": at, "actor": actor, "prev_hash": prev_hash},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _check_case_id(case_id: str) -> None:
    if not isinstance(case_id, str) or not CASE_ID_RE.fullmatch(case_id):
        raise InvalidIdentifierError("case id has an invalid shape")


class CaseStore:
    """One SQLite file holding many cases, isolated by ``case_id``."""

    def __init__(self, path: str | Path, *, clock: Clock = _utc_now) -> None:
        self._clock = clock
        self._batch_open = False
        self._conn = sqlite3.connect(str(path), isolation_level=None)
        try:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.execute("PRAGMA synchronous = FULL")
            self._conn.execute("PRAGMA busy_timeout = 5000")
            migrate(self._conn)
        except BaseException:
            self._conn.close()
            raise

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    @contextmanager
    def batch(self) -> Iterator[None]:
        """Run several writes as one all-or-nothing unit.

        Every write method called inside joins this transaction instead of
        committing on its own. Any exception rolls all of them back. Nested
        calls join the outer batch.
        """
        if self._batch_open:
            yield
            return
        self._conn.execute("BEGIN IMMEDIATE")
        self._batch_open = True
        try:
            yield
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
        else:
            self._conn.execute("COMMIT")
        finally:
            self._batch_open = False

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        if self._batch_open:
            try:
                yield self._conn
            except sqlite3.IntegrityError as error:
                raise StoreConflictError("write rejected by a store constraint") from error
            return
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            yield self._conn
        except sqlite3.IntegrityError as error:
            self._conn.execute("ROLLBACK")
            raise StoreConflictError("write rejected by a store constraint") from error
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
        else:
            self._conn.execute("COMMIT")

    def _require_case(self, conn: sqlite3.Connection, case_id: str) -> None:
        _check_case_id(case_id)
        row = conn.execute("SELECT 1 FROM cases WHERE id = ?", (case_id,)).fetchone()
        if row is None:
            raise CaseNotFoundError("case does not exist")

    # --- cases -----------------------------------------------------------------

    def create_case(self, case_id: str, name: str) -> CaseRecord:
        _check_case_id(case_id)
        created_at = self._clock().isoformat()
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO cases (id, name, created_at) VALUES (?, ?, ?)",
                (case_id, name, created_at),
            )
        return CaseRecord(id=case_id, name=name, created_at=created_at)

    def get_case(self, case_id: str) -> CaseRecord | None:
        _check_case_id(case_id)
        row = self._conn.execute(
            "SELECT id, name, created_at FROM cases WHERE id = ?", (case_id,)
        ).fetchone()
        return None if row is None else CaseRecord(id=row[0], name=row[1], created_at=row[2])

    def list_cases(self) -> list[CaseRecord]:
        rows = self._conn.execute("SELECT id, name, created_at FROM cases ORDER BY id").fetchall()
        return [CaseRecord(id=r[0], name=r[1], created_at=r[2]) for r in rows]

    # --- materials -------------------------------------------------------------

    def add_material(
        self, case_id: str, *, id: str, version: int, kind: str, text_hash: str
    ) -> MaterialRecord:
        with self._tx() as conn:
            self._require_case(conn, case_id)
            conn.execute(
                "INSERT INTO materials (case_id, id, version, kind, text_hash)"
                " VALUES (?, ?, ?, ?, ?)",
                (case_id, id, version, kind, text_hash),
            )
        return MaterialRecord(
            id=id, case_id=case_id, version=version, kind=kind, text_hash=text_hash
        )

    def get_material(self, case_id: str, material_id: str) -> MaterialRecord | None:
        _check_case_id(case_id)
        row = self._conn.execute(
            "SELECT id, case_id, version, kind, text_hash FROM materials"
            " WHERE case_id = ? AND id = ?",
            (case_id, material_id),
        ).fetchone()
        return None if row is None else MaterialRecord(*row)

    def list_materials(self, case_id: str) -> list[MaterialRecord]:
        _check_case_id(case_id)
        rows = self._conn.execute(
            "SELECT id, case_id, version, kind, text_hash FROM materials"
            " WHERE case_id = ? ORDER BY id",
            (case_id,),
        ).fetchall()
        return [MaterialRecord(*r) for r in rows]

    # --- claims ----------------------------------------------------------------

    def add_claim(
        self,
        case_id: str,
        *,
        id: str,
        material_id: str,
        span: tuple[int, int],
        text: str,
        status: str,
    ) -> ClaimRecord:
        with self._tx() as conn:
            self._require_case(conn, case_id)
            conn.execute(
                "INSERT INTO claims (case_id, id, material_id, span_start, span_end, text, status)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (case_id, id, material_id, span[0], span[1], text, status),
            )
        return ClaimRecord(
            id=id, case_id=case_id, material_id=material_id, span=span, text=text, status=status
        )

    def set_claim_status(self, case_id: str, claim_id: str, status: str) -> None:
        with self._tx() as conn:
            self._require_case(conn, case_id)
            cursor = conn.execute(
                "UPDATE claims SET status = ? WHERE case_id = ? AND id = ?",
                (status, case_id, claim_id),
            )
            if cursor.rowcount == 0:
                raise RecordNotFoundError("record does not exist in this case")

    def get_claim(self, case_id: str, claim_id: str) -> ClaimRecord | None:
        _check_case_id(case_id)
        row = self._conn.execute(
            "SELECT id, case_id, material_id, span_start, span_end, text, status FROM claims"
            " WHERE case_id = ? AND id = ?",
            (case_id, claim_id),
        ).fetchone()
        return None if row is None else _claim(row)

    def list_claims(self, case_id: str) -> list[ClaimRecord]:
        _check_case_id(case_id)
        rows = self._conn.execute(
            "SELECT id, case_id, material_id, span_start, span_end, text, status FROM claims"
            " WHERE case_id = ? ORDER BY id",
            (case_id,),
        ).fetchall()
        return [_claim(r) for r in rows]

    # --- sections --------------------------------------------------------------

    def put_section(
        self,
        case_id: str,
        *,
        id: str,
        key: str,
        text: str,
        saved: bool,
        approval: bool,
        updated_at: str,
    ) -> SectionRecord:
        """Insert or replace one section. Section rules are the caller's (domain) job."""
        with self._tx() as conn:
            self._require_case(conn, case_id)
            conn.execute(
                "INSERT INTO sections (case_id, id, key, text, saved, approval, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (case_id, id) DO UPDATE SET"
                " key = excluded.key, text = excluded.text, saved = excluded.saved,"
                " approval = excluded.approval, updated_at = excluded.updated_at",
                (case_id, id, key, text, int(saved), int(approval), updated_at),
            )
        return SectionRecord(
            id=id,
            case_id=case_id,
            key=key,
            text=text,
            saved=saved,
            approval=approval,
            updated_at=updated_at,
        )

    def get_section(self, case_id: str, key: str) -> SectionRecord | None:
        _check_case_id(case_id)
        row = self._conn.execute(
            "SELECT id, case_id, key, text, saved, approval, updated_at FROM sections"
            " WHERE case_id = ? AND key = ?",
            (case_id, key),
        ).fetchone()
        return None if row is None else _section(row)

    def list_sections(self, case_id: str) -> list[SectionRecord]:
        _check_case_id(case_id)
        rows = self._conn.execute(
            "SELECT id, case_id, key, text, saved, approval, updated_at FROM sections"
            " WHERE case_id = ? ORDER BY key",
            (case_id,),
        ).fetchall()
        return [_section(r) for r in rows]

    # --- staged requests -------------------------------------------------------

    def save_staged(
        self,
        case_id: str,
        *,
        id: str,
        content: str,
        content_hash: str,
        destination: str,
        source_versions: tuple[tuple[str, int], ...],
        state: EgressState,
    ) -> StagedRequestRecord:
        """Insert a new staged request. An existing id in this case is a conflict."""
        if not hmac.compare_digest(content_hash, egress_hash(content)):
            raise StoreConflictError("staged hash does not match staged content")
        versions = json.dumps([[name, version] for name, version in source_versions])
        with self._tx() as conn:
            self._require_case(conn, case_id)
            conn.execute(
                "INSERT INTO staged_requests"
                " (case_id, id, content, content_hash, destination, source_versions, state)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (case_id, id, content, content_hash, destination, versions, state.value),
            )
        return StagedRequestRecord(
            id=id,
            case_id=case_id,
            content=content,
            content_hash=content_hash,
            destination=destination,
            source_versions=source_versions,
            state=state,
        )

    def set_staged_state(self, case_id: str, request_id: str, state: EgressState) -> None:
        with self._tx() as conn:
            self._require_case(conn, case_id)
            row = conn.execute(
                "SELECT state FROM staged_requests WHERE case_id = ? AND id = ?",
                (case_id, request_id),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError("record does not exist in this case")
            if not can_transition(EgressState(row[0]), state):
                raise StoreConflictError("staged state change is not allowed")
            conn.execute(
                "UPDATE staged_requests SET state = ? WHERE case_id = ? AND id = ?",
                (state.value, case_id, request_id),
            )

    def get_staged(self, case_id: str, request_id: str) -> StagedRequestRecord | None:
        _check_case_id(case_id)
        row = self._conn.execute(
            "SELECT id, case_id, content, content_hash, destination, source_versions, state"
            " FROM staged_requests WHERE case_id = ? AND id = ?",
            (case_id, request_id),
        ).fetchone()
        return None if row is None else _staged(row)

    def list_staged(self, case_id: str) -> list[StagedRequestRecord]:
        _check_case_id(case_id)
        rows = self._conn.execute(
            "SELECT id, case_id, content, content_hash, destination, source_versions, state"
            " FROM staged_requests WHERE case_id = ? ORDER BY id",
            (case_id,),
        ).fetchall()
        return [_staged(r) for r in rows]

    # --- audit -----------------------------------------------------------------

    def append_audit(self, case_id: str, *, action: str, actor: str) -> AuditRecord:
        """Append one chained audit row. ``action`` and ``actor`` must be plain names."""
        if not isinstance(action, str) or not _ACTION_RE.fullmatch(action):
            raise InvalidIdentifierError("audit action has an invalid shape")
        if not isinstance(actor, str) or not _ACTOR_RE.fullmatch(actor):
            raise InvalidIdentifierError("audit actor has an invalid shape")
        at = self._clock().isoformat()
        with self._tx() as conn:
            self._require_case(conn, case_id)
            prev = conn.execute(
                "SELECT entry_hash FROM audit_entries WHERE case_id = ? ORDER BY id DESC LIMIT 1",
                (case_id,),
            ).fetchone()
            prev_hash = GENESIS_PREV_HASH if prev is None else str(prev[0])
            digest = entry_hash(case_id, action, at, actor, prev_hash)
            cursor = conn.execute(
                "INSERT INTO audit_entries (case_id, action, at, actor, prev_hash, entry_hash)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (case_id, action, at, actor, prev_hash, digest),
            )
            row_id = cursor.lastrowid
        if row_id is None:  # pragma: no cover - sqlite always sets it after INSERT
            raise StoreConflictError("audit row was not created")
        return AuditRecord(
            id=row_id,
            case_id=case_id,
            action=action,
            at=at,
            actor=actor,
            prev_hash=prev_hash,
            entry_hash=digest,
        )

    def list_audit(self, case_id: str) -> list[AuditRecord]:
        _check_case_id(case_id)
        rows = self._conn.execute(
            "SELECT id, case_id, action, at, actor, prev_hash, entry_hash FROM audit_entries"
            " WHERE case_id = ? ORDER BY id",
            (case_id,),
        ).fetchall()
        return [AuditRecord(*r) for r in rows]

    def verify_audit_chain(self, case_id: str) -> bool:
        """True when every row of this case links to the previous row and its hash recomputes."""
        prev = GENESIS_PREV_HASH
        for row in self.list_audit(case_id):
            expected = entry_hash(row.case_id, row.action, row.at, row.actor, row.prev_hash)
            if row.prev_hash != prev or row.entry_hash != expected:
                return False
            prev = row.entry_hash
        return True


def _claim(row: tuple[str, str, str, int, int, str, str]) -> ClaimRecord:
    return ClaimRecord(
        id=row[0],
        case_id=row[1],
        material_id=row[2],
        span=(row[3], row[4]),
        text=row[5],
        status=row[6],
    )


def _section(row: tuple[str, str, str, str, int, int, str]) -> SectionRecord:
    return SectionRecord(
        id=row[0],
        case_id=row[1],
        key=row[2],
        text=row[3],
        saved=bool(row[4]),
        approval=bool(row[5]),
        updated_at=row[6],
    )


def _staged(row: tuple[str, str, str, str, str, str, str]) -> StagedRequestRecord:
    versions = tuple((str(name), int(version)) for name, version in json.loads(row[5]))
    return StagedRequestRecord(
        id=row[0],
        case_id=row[1],
        content=row[2],
        content_hash=row[3],
        destination=row[4],
        source_versions=versions,
        state=EgressState(row[6]),
    )
