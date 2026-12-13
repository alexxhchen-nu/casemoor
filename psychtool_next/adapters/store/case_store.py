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
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Any, Literal, Self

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
from psychtool_next.adapters.store.schema import check_store_file, migrate
from psychtool_next.domain.egress import EgressState, can_transition
from psychtool_next.domain.egress import content_hash as egress_hash

CASE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
# Audit entries hold names, never free text: no content can enter the log.
_ACTION_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}(\.[a-z][a-z0-9_]{0,31}){1,3}$")
_ACTOR_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")
# Optional audit details are names, ids and digests, never free text.
_OBJECT_TYPE_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_OBJECT_ID_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.:-]{0,127}$")
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_DESTINATION_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_VALUE_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.:-]{0,63}$")
GENESIS_PREV_HASH = "0" * 64

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def entry_hash(
    case_id: str,
    action: str,
    at: str,
    actor: str,
    prev_hash: str,
    details: Mapping[str, str | int | None] | None = None,
) -> str:
    """SHA-256 over the canonical JSON of the audit fields and the previous hash.

    ``details`` (object, hash, target, count, value) join the JSON only when set,
    so a row without them hashes exactly as it did before they existed.
    """
    fields: dict[str, str | int] = {
        "case_id": case_id,
        "action": action,
        "at": at,
        "actor": actor,
        "prev_hash": prev_hash,
    }
    fields.update({k: v for k, v in (details or {}).items() if v is not None})
    canonical = json.dumps(
        fields,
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
        # Read-only look first: a foreign file must not see the WAL switch or a migration.
        check_store_file(path)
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

    def create_case(
        self, case_id: str, name: str, *, synthetic_confirmed_at: str | None = None
    ) -> CaseRecord:
        _check_case_id(case_id)
        created_at = self._clock().isoformat()
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO cases (id, name, created_at, synthetic_confirmed_at)"
                " VALUES (?, ?, ?, ?)",
                (case_id, name, created_at, synthetic_confirmed_at),
            )
        return CaseRecord(
            id=case_id,
            name=name,
            created_at=created_at,
            synthetic_confirmed_at=synthetic_confirmed_at,
        )

    def get_case(self, case_id: str) -> CaseRecord | None:
        _check_case_id(case_id)
        row = self._conn.execute(
            "SELECT id, name, created_at, synthetic_confirmed_at FROM cases WHERE id = ?",
            (case_id,),
        ).fetchone()
        return None if row is None else CaseRecord(*row)

    def list_cases(self) -> list[CaseRecord]:
        rows = self._conn.execute(
            "SELECT id, name, created_at, synthetic_confirmed_at FROM cases ORDER BY id"
        ).fetchall()
        return [CaseRecord(*r) for r in rows]

    def confirm_synthetic(self, case_id: str, *, actor: str = "clinician") -> bool:
        """Record the per-case synthetic-material confirmation once (idempotent).

        Returns True when this call recorded it. The audit row
        ``case.confirm_synthetic`` is written in the same transaction and only
        when the confirmation changed, so a repeat call adds no row.
        """
        at = self._clock().isoformat()
        with self.batch():
            with self._tx() as conn:
                self._require_case(conn, case_id)
                changed = (
                    conn.execute(
                        "UPDATE cases SET synthetic_confirmed_at = ?"
                        " WHERE id = ? AND synthetic_confirmed_at IS NULL",
                        (at, case_id),
                    ).rowcount
                    == 1
                )
            if changed:
                self.append_audit(
                    case_id,
                    action="case.confirm_synthetic",
                    actor=actor,
                    object_type="case",
                    object_id=case_id,
                )
        return changed

    def set_known_names(self, case_id: str, names: Sequence[str]) -> None:
        """Replace the clinician's list of names to mask for this case."""
        with self._tx() as conn:
            self._require_case(conn, case_id)
            conn.execute("DELETE FROM known_names WHERE case_id = ?", (case_id,))
            for name in dict.fromkeys(names):
                conn.execute(
                    "INSERT INTO known_names (case_id, name) VALUES (?, ?)", (case_id, name)
                )

    def list_known_names(self, case_id: str) -> list[str]:
        """Known names of this case, sorted."""
        _check_case_id(case_id)
        rows = self._conn.execute(
            "SELECT name FROM known_names WHERE case_id = ? ORDER BY name", (case_id,)
        ).fetchall()
        return [r[0] for r in rows]

    # --- materials -------------------------------------------------------------

    def add_material(
        self,
        case_id: str,
        *,
        id: str,
        version: int,
        kind: str,
        text_hash: str,
        title: str = "",
        provider: str = "",
        date: str = "",
        paragraphs: Sequence[NewParagraph] = (),
    ) -> MaterialRecord:
        """Add a material version and its paragraphs; older versions stay, marked not current.

        A version must be higher than every stored version of the same id.
        """
        with self._tx() as conn:
            self._require_case(conn, case_id)
            self._demote_older(conn, "materials", case_id, id, version)
            conn.execute(
                "INSERT INTO materials"
                " (case_id, id, version, kind, text_hash, title, provider, date, is_current)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)",
                (case_id, id, version, kind, text_hash, title, provider, date),
            )
            for index, paragraph in enumerate(paragraphs, start=1):
                passage_id = paragraph.passage_id or f"p{index:03d}"
                conn.execute(
                    "INSERT INTO material_paragraphs"
                    " (case_id, material_id, version, paragraph_index, passage_id, text)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (case_id, id, version, index, passage_id, paragraph.text),
                )
        return MaterialRecord(
            id=id,
            case_id=case_id,
            version=version,
            kind=kind,
            text_hash=text_hash,
            title=title,
            provider=provider,
            date=date,
        )

    @staticmethod
    def _demote_older(
        conn: sqlite3.Connection, table: Literal["materials", "claims", "sections"],
        case_id: str, row_id: str, version: int,
    ) -> None:  # fmt: skip
        """Mark earlier versions of ``row_id`` not current; refuse a version that is not newer."""
        # ``table`` is a closed set of constant names, never caller text.
        sql = _LATEST_VERSION_SQL[table]
        latest = conn.execute(sql, (case_id, row_id)).fetchone()[0]
        if latest is not None and version <= latest:
            raise StoreConflictError("version must be higher than the stored versions")
        conn.execute(_DEMOTE_SQL[table], (case_id, row_id))

    def get_material(self, case_id: str, material_id: str) -> MaterialRecord | None:
        """The current version of a material."""
        _check_case_id(case_id)
        row = self._conn.execute(
            _MATERIAL_SELECT + " WHERE case_id = ? AND id = ? AND is_current = 1",
            (case_id, material_id),
        ).fetchone()
        return None if row is None else _material(row)

    def list_materials(self, case_id: str) -> list[MaterialRecord]:
        """Current versions only, ordered by id."""
        _check_case_id(case_id)
        rows = self._conn.execute(
            _MATERIAL_SELECT + " WHERE case_id = ? AND is_current = 1 ORDER BY id",
            (case_id,),
        ).fetchall()
        return [_material(r) for r in rows]

    def list_material_versions(self, case_id: str, material_id: str) -> list[MaterialRecord]:
        """Every stored version of one material, oldest first."""
        _check_case_id(case_id)
        rows = self._conn.execute(
            _MATERIAL_SELECT + " WHERE case_id = ? AND id = ? ORDER BY version",
            (case_id, material_id),
        ).fetchall()
        return [_material(r) for r in rows]

    def list_paragraphs(
        self, case_id: str, material_id: str, version: int | None = None
    ) -> list[ParagraphRecord]:
        """Paragraphs of one material version (the current one by default), in order."""
        _check_case_id(case_id)
        rows = self._conn.execute(
            "SELECT p.case_id, p.material_id, p.version, p.paragraph_index, p.passage_id, p.text"
            " FROM material_paragraphs p JOIN materials m"
            " ON m.case_id = p.case_id AND m.id = p.material_id AND m.version = p.version"
            " WHERE p.case_id = ? AND p.material_id = ?"
            " AND ((? IS NULL AND m.is_current = 1) OR p.version = ?)"
            " ORDER BY p.paragraph_index",
            (case_id, material_id, version, version),
        ).fetchall()
        return [ParagraphRecord(*r) for r in rows]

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
        version: int = 1,
        material_version: int | None = None,
        passage_id: str | None = None,
        provider_role: str = "",
        observation_setting: str = "",
        record_time: str = "",
        event_time: str | None = None,
        category: str = "",
        topic: str = "",
        evidence_ids: Sequence[str] = (),
    ) -> ClaimRecord:
        """Add a claim version. Earlier versions stay, marked not current.

        ``material_version`` defaults to the current version of the material.
        ``evidence_ids`` must name evidence rows of this case.
        """
        cited = tuple(sorted(set(evidence_ids)))
        with self._tx() as conn:
            self._require_case(conn, case_id)
            if material_version is None:
                found = conn.execute(
                    "SELECT version FROM materials WHERE case_id = ? AND id = ? AND is_current = 1",
                    (case_id, material_id),
                ).fetchone()
                if found is None:
                    raise StoreConflictError("write rejected by a store constraint")
                material_version = int(found[0])
            self._demote_older(conn, "claims", case_id, id, version)
            conn.execute(
                "INSERT INTO claims (case_id, id, version, material_id, material_version,"
                " passage_id, span_start, span_end, text, status, provider_role,"
                " observation_setting, record_time, event_time, category, topic, is_current)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)",
                (
                    case_id,
                    id,
                    version,
                    material_id,
                    material_version,
                    passage_id,
                    span[0],
                    span[1],
                    text,
                    status,
                    provider_role,
                    observation_setting,
                    record_time,
                    event_time,
                    category,
                    topic,
                ),
            )
            for evidence_id in cited:
                conn.execute(
                    "INSERT INTO claim_evidence (case_id, claim_id, claim_version, evidence_id)"
                    " VALUES (?, ?, ?, ?)",
                    (case_id, id, version, evidence_id),
                )
        return ClaimRecord(
            id=id,
            case_id=case_id,
            material_id=material_id,
            span=span,
            text=text,
            status=status,
            version=version,
            material_version=material_version,
            passage_id=passage_id,
            provider_role=provider_role,
            observation_setting=observation_setting,
            record_time=record_time,
            event_time=event_time,
            category=category,
            topic=topic,
            evidence_ids=cited,
        )

    def set_claim_status(self, case_id: str, claim_id: str, status: str) -> None:
        with self._tx() as conn:
            self._require_case(conn, case_id)
            cursor = conn.execute(
                "UPDATE claims SET status = ? WHERE case_id = ? AND id = ? AND is_current = 1",
                (status, case_id, claim_id),
            )
            if cursor.rowcount == 0:
                raise RecordNotFoundError("record does not exist in this case")

    def get_claim(self, case_id: str, claim_id: str) -> ClaimRecord | None:
        """The current version of a claim."""
        _check_case_id(case_id)
        rows = self._conn.execute(
            _CLAIM_SELECT + " WHERE case_id = ? AND id = ? AND is_current = 1",
            (case_id, claim_id),
        ).fetchall()
        return self._claims(case_id, rows)[0] if rows else None

    def list_claims(self, case_id: str) -> list[ClaimRecord]:
        """Current versions only, ordered by id."""
        _check_case_id(case_id)
        rows = self._conn.execute(
            _CLAIM_SELECT + " WHERE case_id = ? AND is_current = 1 ORDER BY id",
            (case_id,),
        ).fetchall()
        return self._claims(case_id, rows)

    def list_claim_versions(self, case_id: str, claim_id: str) -> list[ClaimRecord]:
        """Every stored version of one claim, oldest first."""
        _check_case_id(case_id)
        rows = self._conn.execute(
            _CLAIM_SELECT + " WHERE case_id = ? AND id = ? ORDER BY version",
            (case_id, claim_id),
        ).fetchall()
        return self._claims(case_id, rows)

    def _claims(self, case_id: str, rows: list[tuple[Any, ...]]) -> list[ClaimRecord]:
        links: dict[tuple[str, int], list[str]] = {}
        for claim_id, claim_version, evidence_id in self._conn.execute(
            "SELECT claim_id, claim_version, evidence_id FROM claim_evidence"
            " WHERE case_id = ? ORDER BY evidence_id",
            (case_id,),
        ):
            links.setdefault((claim_id, claim_version), []).append(evidence_id)
        return [_claim(r, tuple(links.get((r[0], r[7]), ()))) for r in rows]

    # --- evidence and dimensions -----------------------------------------------

    def put_evidence(self, case_id: str, evidence: NewEvidence) -> EvidenceRecord:
        """Insert or replace one evidence row of this case."""
        with self._tx() as conn:
            self._require_case(conn, case_id)
            conn.execute(
                "INSERT INTO evidence (case_id, id, material_id, material_version, passage_id,"
                " span_start, span_end, quote, suggested_category, category_reason,"
                " suggested_role, role_reason, category, role, suggested_dimension_id,"
                " dim_state_suggested, dim_reason, dimension_choice, dimension_id, status,"
                " rules_version, dim_rules_version)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (case_id, id) DO UPDATE SET"
                " material_id = excluded.material_id,"
                " material_version = excluded.material_version, passage_id = excluded.passage_id,"
                " span_start = excluded.span_start, span_end = excluded.span_end,"
                " quote = excluded.quote, suggested_category = excluded.suggested_category,"
                " category_reason = excluded.category_reason,"
                " suggested_role = excluded.suggested_role, role_reason = excluded.role_reason,"
                " category = excluded.category, role = excluded.role,"
                " suggested_dimension_id = excluded.suggested_dimension_id,"
                " dim_state_suggested = excluded.dim_state_suggested,"
                " dim_reason = excluded.dim_reason, dimension_choice = excluded.dimension_choice,"
                " dimension_id = excluded.dimension_id, status = excluded.status,"
                " rules_version = excluded.rules_version,"
                " dim_rules_version = excluded.dim_rules_version",
                (
                    case_id,
                    evidence.id,
                    evidence.material_id,
                    evidence.material_version,
                    evidence.passage_id,
                    evidence.span[0],
                    evidence.span[1],
                    evidence.quote,
                    evidence.suggested_category,
                    evidence.category_reason,
                    evidence.suggested_role,
                    evidence.role_reason,
                    evidence.category,
                    evidence.role,
                    evidence.suggested_dimension_id,
                    evidence.dim_state_suggested,
                    evidence.dim_reason,
                    evidence.dimension_choice,
                    evidence.dimension_id,
                    evidence.status,
                    evidence.rules_version,
                    evidence.dim_rules_version,
                ),
            )
        return EvidenceRecord(case_id=case_id, **vars(evidence))

    def get_evidence(self, case_id: str, evidence_id: str) -> EvidenceRecord | None:
        _check_case_id(case_id)
        row = self._conn.execute(
            _EVIDENCE_SELECT + " WHERE case_id = ? AND id = ?", (case_id, evidence_id)
        ).fetchone()
        return None if row is None else _evidence(row)

    def list_evidence(self, case_id: str) -> list[EvidenceRecord]:
        _check_case_id(case_id)
        rows = self._conn.execute(
            _EVIDENCE_SELECT + " WHERE case_id = ? ORDER BY id", (case_id,)
        ).fetchall()
        return [_evidence(r) for r in rows]

    def put_dimension(self, case_id: str, dimension: NewDimension) -> DimensionRecord:
        """Insert or replace one dimension name of this case."""
        with self._tx() as conn:
            self._require_case(conn, case_id)
            conn.execute(
                "INSERT INTO dimensions (case_id, id, list_material_id, list_version,"
                " passage_id, span_start, span_end, name) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (case_id, id) DO UPDATE SET"
                " list_material_id = excluded.list_material_id,"
                " list_version = excluded.list_version, passage_id = excluded.passage_id,"
                " span_start = excluded.span_start, span_end = excluded.span_end,"
                " name = excluded.name",
                (
                    case_id,
                    dimension.id,
                    dimension.list_material_id,
                    dimension.list_version,
                    dimension.passage_id,
                    dimension.span[0],
                    dimension.span[1],
                    dimension.name,
                ),
            )
        return DimensionRecord(case_id=case_id, **vars(dimension))

    def list_dimensions(self, case_id: str) -> list[DimensionRecord]:
        _check_case_id(case_id)
        rows = self._conn.execute(
            "SELECT id, list_material_id, list_version, passage_id, span_start, span_end, name,"
            " case_id FROM dimensions WHERE case_id = ? ORDER BY id",
            (case_id,),
        ).fetchall()
        return [
            DimensionRecord(
                id=r[0],
                list_material_id=r[1],
                list_version=r[2],
                passage_id=r[3],
                span=(r[4], r[5]),
                name=r[6],
                case_id=r[7],
            )
            for r in rows
        ]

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
        version: int | None = None,
        template_version: int | None = None,
        review_gate: str = "standard",
        reviewer: str | None = None,
        claim_ids: Sequence[str] | None = None,
    ) -> SectionRecord:
        """Insert or replace one section. Section rules are the caller's (domain) job.

        ``version`` defaults to the stored latest (or 1 for a new section) and
        replaces that row. A higher version is added and the earlier ones stay,
        marked not current; a lower one is refused. ``template_version`` keeps
        the stored value when ``None``. ``claim_ids`` replaces the cited claims
        of this version; ``None`` leaves them as they are. Every cited claim must
        exist (current version) in this case.
        """
        with self._tx() as conn:
            self._require_case(conn, case_id)
            latest = conn.execute(
                "SELECT MAX(version) FROM sections WHERE case_id = ? AND id = ?",
                (case_id, id),
            ).fetchone()[0]
            target = version if version is not None else (latest or 1)
            if latest is not None and target < latest:
                raise StoreConflictError("version must be higher than the stored versions")
            if latest is not None and target > latest:
                conn.execute(_DEMOTE_SQL["sections"], (case_id, id))
            conn.execute(
                "INSERT INTO sections (case_id, id, version, key, text, saved, approval,"
                " updated_at, template_version, review_gate, reviewer, is_current)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)"
                " ON CONFLICT (case_id, id, version) DO UPDATE SET"
                " key = excluded.key, text = excluded.text, saved = excluded.saved,"
                " approval = excluded.approval, updated_at = excluded.updated_at,"
                " template_version = COALESCE(excluded.template_version,"
                " sections.template_version),"
                " review_gate = excluded.review_gate, reviewer = excluded.reviewer",
                (
                    case_id,
                    id,
                    target,
                    key,
                    text,
                    int(saved),
                    int(approval),
                    updated_at,
                    template_version,
                    review_gate,
                    reviewer,
                ),
            )
            if claim_ids is not None:
                self._replace_section_claims(conn, case_id, id, target, claim_ids)
            row = conn.execute(
                _SECTION_SELECT + " WHERE case_id = ? AND id = ? AND version = ?",
                (case_id, id, target),
            ).fetchone()
            stored = self._sections(conn, case_id, [row])[0]
        return stored

    @staticmethod
    def _replace_section_claims(
        conn: sqlite3.Connection,
        case_id: str,
        section_id: str,
        section_version: int,
        claim_ids: Sequence[str],
    ) -> None:
        conn.execute(
            "DELETE FROM section_claims WHERE case_id = ? AND section_id = ?"
            " AND section_version = ?",
            (case_id, section_id, section_version),
        )
        for ordinal, claim_id in enumerate(dict.fromkeys(claim_ids), start=1):
            cursor = conn.execute(
                "INSERT INTO section_claims"
                " (case_id, section_id, section_version, claim_id, claim_version, ordinal)"
                " SELECT c.case_id, ?, ?, c.id, c.version, ? FROM claims c"
                " WHERE c.case_id = ? AND c.id = ? AND c.is_current = 1",
                (section_id, section_version, ordinal, case_id, claim_id),
            )
            if cursor.rowcount != 1:
                raise RecordNotFoundError("record does not exist in this case")

    def save_section_with_audit(
        self,
        case_id: str,
        *,
        id: str,
        key: str,
        text: str,
        saved: bool,
        approval: bool,
        updated_at: str,
        action: str,
        actor: str,
        template_version: int | None = None,
        review_gate: str = "standard",
        reviewer: str | None = None,
        claim_ids: Sequence[str] | None = None,
    ) -> tuple[SectionRecord, AuditRecord]:
        """Write a section and its audit entry in one transaction.

        If either write fails, neither is kept.
        """
        with self.batch():
            section = self.put_section(
                case_id,
                id=id,
                key=key,
                text=text,
                saved=saved,
                approval=approval,
                updated_at=updated_at,
                template_version=template_version,
                review_gate=review_gate,
                reviewer=reviewer,
                claim_ids=claim_ids,
            )
            entry = self.append_audit(case_id, action=action, actor=actor)
        return section, entry

    def get_section(self, case_id: str, key: str) -> SectionRecord | None:
        """The current section with this key."""
        _check_case_id(case_id)
        rows = self._conn.execute(
            _SECTION_SELECT + " WHERE case_id = ? AND key = ? AND is_current = 1",
            (case_id, key),
        ).fetchall()
        return self._sections(self._conn, case_id, rows)[0] if rows else None

    def list_sections(self, case_id: str) -> list[SectionRecord]:
        """Current versions only, ordered by key."""
        _check_case_id(case_id)
        rows = self._conn.execute(
            _SECTION_SELECT + " WHERE case_id = ? AND is_current = 1 ORDER BY key",
            (case_id,),
        ).fetchall()
        return self._sections(self._conn, case_id, rows)

    def list_section_versions(self, case_id: str, section_id: str) -> list[SectionRecord]:
        """Every stored version of one section, oldest first."""
        _check_case_id(case_id)
        rows = self._conn.execute(
            _SECTION_SELECT + " WHERE case_id = ? AND id = ? ORDER BY version",
            (case_id, section_id),
        ).fetchall()
        return self._sections(self._conn, case_id, rows)

    @staticmethod
    def _sections(
        conn: sqlite3.Connection, case_id: str, rows: list[tuple[Any, ...]]
    ) -> list[SectionRecord]:
        cited: dict[tuple[str, int], list[str]] = {}
        for section_id, section_version, claim_id in conn.execute(
            "SELECT section_id, section_version, claim_id FROM section_claims"
            " WHERE case_id = ? ORDER BY ordinal",
            (case_id,),
        ):
            cited.setdefault((section_id, section_version), []).append(claim_id)
        return [_section(r, tuple(cited.get((r[0], r[7]), ()))) for r in rows]

    # --- sentences -------------------------------------------------------------

    def replace_sentences(
        self,
        case_id: str,
        section_id: str,
        sentences: Sequence[NewSentence],
        *,
        section_version: int | None = None,
    ) -> list[SentenceRecord]:
        """Replace the sentences (and their evidence links) of one section version.

        The current version is used by default. Every cited evidence row must
        exist in this case.
        """
        with self._tx() as conn:
            self._require_case(conn, case_id)
            version = self._section_version(conn, case_id, section_id, section_version)
            conn.execute(
                "DELETE FROM section_sentences WHERE case_id = ? AND section_id = ?"
                " AND section_version = ?",
                (case_id, section_id, version),
            )
            for sentence in sentences:
                conn.execute(
                    "INSERT INTO section_sentences"
                    " (case_id, section_id, section_version, id, ordinal, text, state)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        case_id,
                        section_id,
                        version,
                        sentence.id,
                        sentence.ordinal,
                        sentence.text,
                        sentence.state,
                    ),
                )
                for evidence_id in sorted(set(sentence.evidence_ids)):
                    conn.execute(
                        "INSERT INTO sentence_evidence"
                        " (case_id, section_id, section_version, sentence_id, evidence_id)"
                        " VALUES (?, ?, ?, ?, ?)",
                        (case_id, section_id, version, sentence.id, evidence_id),
                    )
        return self.list_sentences(case_id, section_id, section_version=version)

    @staticmethod
    def _section_version(
        conn: sqlite3.Connection, case_id: str, section_id: str, version: int | None
    ) -> int:
        row = conn.execute(
            "SELECT version FROM sections WHERE case_id = ? AND id = ?"
            " AND ((? IS NULL AND is_current = 1) OR version = ?)",
            (case_id, section_id, version, version),
        ).fetchone()
        if row is None:
            raise RecordNotFoundError("record does not exist in this case")
        return int(row[0])

    def list_sentences(
        self, case_id: str, section_id: str, *, section_version: int | None = None
    ) -> list[SentenceRecord]:
        """Sentences of one section version (the current one by default), in order."""
        _check_case_id(case_id)
        rows = self._conn.execute(
            "SELECT s.id, s.section_version, s.ordinal, s.text, s.state FROM section_sentences s"
            " JOIN sections x ON x.case_id = s.case_id AND x.id = s.section_id"
            " AND x.version = s.section_version"
            " WHERE s.case_id = ? AND s.section_id = ?"
            " AND ((? IS NULL AND x.is_current = 1) OR s.section_version = ?)"
            " ORDER BY s.ordinal",
            (case_id, section_id, section_version, section_version),
        ).fetchall()
        links: dict[tuple[int, str], list[str]] = {}
        for version, sentence_id, evidence_id in self._conn.execute(
            "SELECT section_version, sentence_id, evidence_id FROM sentence_evidence"
            " WHERE case_id = ? AND section_id = ? ORDER BY evidence_id",
            (case_id, section_id),
        ):
            links.setdefault((version, sentence_id), []).append(evidence_id)
        return [
            SentenceRecord(
                case_id=case_id,
                section_id=section_id,
                section_version=r[1],
                id=r[0],
                ordinal=r[2],
                text=r[3],
                state=r[4],
                evidence_ids=tuple(links.get((r[1], r[0]), ())),
            )
            for r in rows
        ]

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

    def put_staged_history(self, case_id: str, history: StagedHistoryRecord) -> None:
        """Insert the legacy history of a staged request that already exists in this case."""
        if history.case_id != case_id:
            raise InvalidIdentifierError("case id has an invalid shape")
        categories = json.dumps(list(history.identifier_categories))
        evidence = json.dumps([[name, list(ids)] for name, ids in history.source_evidence_ids])
        with self._tx() as conn:
            self._require_case(conn, case_id)
            conn.execute(
                "INSERT INTO staged_request_history (case_id, request_id, source_status, purpose,"
                " data_tier, identifier_categories, approval_mode, reviewer, approval_reason,"
                " prepared_at, approved_at, sent_at, source_evidence_ids)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    case_id,
                    history.request_id,
                    history.source_status,
                    history.purpose,
                    history.data_tier,
                    categories,
                    history.approval_mode,
                    history.reviewer,
                    history.approval_reason,
                    history.prepared_at,
                    history.approved_at,
                    history.sent_at,
                    evidence,
                ),
            )

    def update_staged_history(
        self,
        case_id: str,
        request_id: str,
        *,
        approval_mode: str | None = None,
        reviewer: str | None = None,
        approval_reason: str | None = None,
        approved_at: str | None = None,
        sent_at: str | None = None,
    ) -> None:
        """Fill in approval and send facts of a request. ``None`` keeps the stored value."""
        with self._tx() as conn:
            self._require_case(conn, case_id)
            cursor = conn.execute(
                "UPDATE staged_request_history SET"
                " approval_mode = COALESCE(?, approval_mode), reviewer = COALESCE(?, reviewer),"
                " approval_reason = COALESCE(?, approval_reason),"
                " approved_at = COALESCE(?, approved_at), sent_at = COALESCE(?, sent_at)"
                " WHERE case_id = ? AND request_id = ?",
                (
                    approval_mode,
                    reviewer,
                    approval_reason,
                    approved_at,
                    sent_at,
                    case_id,
                    request_id,
                ),
            )
            if cursor.rowcount == 0:
                raise RecordNotFoundError("record does not exist in this case")

    def get_staged_history(self, case_id: str, request_id: str) -> StagedHistoryRecord | None:
        _check_case_id(case_id)
        row = self._conn.execute(
            "SELECT request_id, source_status, purpose, data_tier, identifier_categories,"
            " approval_mode, reviewer, approval_reason, prepared_at, approved_at, sent_at,"
            " source_evidence_ids FROM staged_request_history WHERE case_id = ? AND request_id = ?",
            (case_id, request_id),
        ).fetchone()
        if row is None:
            return None
        return StagedHistoryRecord(
            case_id=case_id,
            request_id=row[0],
            source_status=row[1],
            purpose=row[2],
            data_tier=row[3],
            identifier_categories=tuple(json.loads(row[4])),
            approval_mode=row[5],
            reviewer=row[6],
            approval_reason=row[7],
            prepared_at=row[8],
            approved_at=row[9],
            sent_at=row[10],
            source_evidence_ids=tuple((n, tuple(ids)) for n, ids in json.loads(row[11])),
        )

    # --- audit -----------------------------------------------------------------

    def append_audit(
        self,
        case_id: str,
        *,
        action: str,
        actor: str,
        object_type: str | None = None,
        object_id: str | None = None,
        content_hash: str | None = None,
        destination: str | None = None,
        item_count: int | None = None,
        value: str | None = None,
    ) -> AuditRecord:
        """Append one chained audit row. Every field must be a plain name, id or digest."""
        if not isinstance(action, str) or not _ACTION_RE.fullmatch(action):
            raise InvalidIdentifierError("audit action has an invalid shape")
        if not isinstance(actor, str) or not _ACTOR_RE.fullmatch(actor):
            raise InvalidIdentifierError("audit actor has an invalid shape")
        for text, pattern in (
            (object_type, _OBJECT_TYPE_RE),
            (object_id, _OBJECT_ID_RE),
            (content_hash, _DIGEST_RE),
            (destination, _DESTINATION_RE),
            (value, _VALUE_RE),
        ):
            if text is not None and (not isinstance(text, str) or not pattern.fullmatch(text)):
                raise InvalidIdentifierError("audit detail has an invalid shape")
        if item_count is not None and (
            isinstance(item_count, bool) or not isinstance(item_count, int) or item_count < 0
        ):
            raise InvalidIdentifierError("audit detail has an invalid shape")
        details: dict[str, str | int | None] = {
            "object_type": object_type,
            "object_id": object_id,
            "content_hash": content_hash,
            "destination": destination,
            "item_count": item_count,
            "value": value,
        }
        at = self._clock().isoformat()
        with self._tx() as conn:
            self._require_case(conn, case_id)
            prev = conn.execute(
                "SELECT entry_hash FROM audit_entries WHERE case_id = ? ORDER BY id DESC LIMIT 1",
                (case_id,),
            ).fetchone()
            prev_hash = GENESIS_PREV_HASH if prev is None else str(prev[0])
            digest = entry_hash(case_id, action, at, actor, prev_hash, details)
            cursor = conn.execute(
                "INSERT INTO audit_entries (case_id, action, at, actor, prev_hash, entry_hash,"
                " object_type, object_id, content_hash, destination, item_count, value)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    case_id,
                    action,
                    at,
                    actor,
                    prev_hash,
                    digest,
                    object_type,
                    object_id,
                    content_hash,
                    destination,
                    item_count,
                    value,
                ),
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
            object_type=object_type,
            object_id=object_id,
            content_hash=content_hash,
            destination=destination,
            item_count=item_count,
            value=value,
        )

    def list_audit(self, case_id: str) -> list[AuditRecord]:
        _check_case_id(case_id)
        rows = self._conn.execute(
            "SELECT id, case_id, action, at, actor, prev_hash, entry_hash, object_type,"
            " object_id, content_hash, destination, item_count, value FROM audit_entries"
            " WHERE case_id = ? ORDER BY id",
            (case_id,),
        ).fetchall()
        return [AuditRecord(*r) for r in rows]

    def verify_audit_chain(self, case_id: str) -> bool:
        """True when every row of this case links to the previous row and its hash recomputes."""
        prev = GENESIS_PREV_HASH
        for row in self.list_audit(case_id):
            expected = entry_hash(
                row.case_id,
                row.action,
                row.at,
                row.actor,
                row.prev_hash,
                {
                    "object_type": row.object_type,
                    "object_id": row.object_id,
                    "content_hash": row.content_hash,
                    "destination": row.destination,
                    "item_count": row.item_count,
                    "value": row.value,
                },
            )
            if row.prev_hash != prev or row.entry_hash != expected:
                return False
            prev = row.entry_hash
        return True


_MATERIAL_SELECT = (
    "SELECT id, case_id, version, kind, text_hash, title, provider, date, is_current FROM materials"
)
_CLAIM_SELECT = (
    "SELECT id, case_id, material_id, span_start, span_end, text, status, version,"
    " material_version, passage_id, provider_role, observation_setting, record_time,"
    " event_time, category, topic, is_current FROM claims"
)
_SECTION_SELECT = (
    "SELECT id, case_id, key, text, saved, approval, updated_at, version, template_version,"
    " review_gate, reviewer, is_current FROM sections"
)
_EVIDENCE_SELECT = (
    "SELECT id, material_id, material_version, passage_id, span_start, span_end, quote,"
    " suggested_category, category_reason, suggested_role, role_reason, rules_version,"
    " category, role, suggested_dimension_id, dim_state_suggested, dim_reason,"
    " dimension_choice, dimension_id, status, dim_rules_version, case_id FROM evidence"
)
# One fixed statement per versioned table; no table name is ever formatted into SQL.
_LATEST_VERSION_SQL: Mapping[str, str] = {
    "materials": "SELECT MAX(version) FROM materials WHERE case_id = ? AND id = ?",
    "claims": "SELECT MAX(version) FROM claims WHERE case_id = ? AND id = ?",
    "sections": "SELECT MAX(version) FROM sections WHERE case_id = ? AND id = ?",
}
_DEMOTE_SQL: Mapping[str, str] = {
    "materials": "UPDATE materials SET is_current = 0 WHERE case_id = ? AND id = ?",
    "claims": "UPDATE claims SET is_current = 0 WHERE case_id = ? AND id = ?",
    "sections": "UPDATE sections SET is_current = 0 WHERE case_id = ? AND id = ?",
}


def _material(row: tuple[Any, ...]) -> MaterialRecord:
    return MaterialRecord(
        id=row[0],
        case_id=row[1],
        version=row[2],
        kind=row[3],
        text_hash=row[4],
        title=row[5],
        provider=row[6],
        date=row[7],
        is_current=bool(row[8]),
    )


def _claim(row: tuple[Any, ...], evidence_ids: tuple[str, ...]) -> ClaimRecord:
    return ClaimRecord(
        id=row[0],
        case_id=row[1],
        material_id=row[2],
        span=(row[3], row[4]),
        text=row[5],
        status=row[6],
        version=row[7],
        material_version=row[8],
        passage_id=row[9],
        provider_role=row[10],
        observation_setting=row[11],
        record_time=row[12],
        event_time=row[13],
        category=row[14],
        topic=row[15],
        is_current=bool(row[16]),
        evidence_ids=evidence_ids,
    )


def _section(row: tuple[Any, ...], claim_ids: tuple[str, ...]) -> SectionRecord:
    return SectionRecord(
        id=row[0],
        case_id=row[1],
        key=row[2],
        text=row[3],
        saved=bool(row[4]),
        approval=bool(row[5]),
        updated_at=row[6],
        version=row[7],
        template_version=row[8],
        review_gate=row[9],
        reviewer=row[10],
        is_current=bool(row[11]),
        claim_ids=claim_ids,
    )


def _evidence(row: tuple[Any, ...]) -> EvidenceRecord:
    return EvidenceRecord(
        id=row[0],
        material_id=row[1],
        material_version=row[2],
        passage_id=row[3],
        span=(row[4], row[5]),
        quote=row[6],
        suggested_category=row[7],
        category_reason=row[8],
        suggested_role=row[9],
        role_reason=row[10],
        rules_version=row[11],
        category=row[12],
        role=row[13],
        suggested_dimension_id=row[14],
        dim_state_suggested=row[15],
        dim_reason=row[16],
        dimension_choice=row[17],
        dimension_id=row[18],
        status=row[19],
        dim_rules_version=row[20],
        case_id=row[21],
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
