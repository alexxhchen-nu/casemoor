"""Egress use cases: prepare, approve, send and recovery (R4.2-R4.7, R5.5).

Three separate calls, as the domain state machine requires. ``prepare`` stores
the exact payload, destination, source versions and sha256 hash. ``approve``
binds the hash the reviewer saw and never sends. ``send`` is one-shot: it
rebuilds the domain request from the stored row, recomputes the hash of the
stored content, claims the ``sending`` state in the store before the transport
runs, and records the final state afterwards.

Terminal states (``sent``, ``uncertain``, ``blocked``) refuse another send. A
request left in ``sending`` by a crash is moved to ``uncertain`` at startup
(``recover_interrupted``), so it can never be replayed.

Persistence goes through the structural ``EgressStore`` protocol, which the
SQLite ``CaseStore`` satisfies. This module imports no adapter. Audit rows hold
names, ids and digests only, never content.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final, Protocol

from psychtool_next.domain.egress import (
    EgressApprovalError,
    EgressHashMismatchError,
    EgressRequest,
    EgressState,
    EgressStateError,
    OutputCheck,
    SendOutcome,
    Staged,
    Transport,
)

ACTION_PREPARE: Final = "egress.prepare"
ACTION_APPROVE: Final = "egress.approve"
ACTION_SEND: Final = "egress.send"
ACTION_UNCERTAIN: Final = "egress.send_uncertain"
ACTION_OUTPUT_BLOCKED: Final = "egress.output_blocked"
ACTION_INVALIDATE: Final = "egress.invalidate"
ACTION_RECOVERED: Final = "egress.send_lock_recovered"
ACTOR: Final = "clinician"
SYNTHETIC_AUTO_REVIEWER: Final = "synthetic-auto"
_DIGEST_RE: Final = re.compile(r"[0-9a-f]{64}")
_NO_MATCH_DIGEST: Final = "0" * 64

Clock = Callable[[], datetime]


class EgressNotFound(LookupError):
    """No staged request with this id in this case."""


class SendNotClaimed(EgressStateError):
    """The request could not be claimed for sending; nothing was delivered."""


class StagedView(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def content(self) -> str: ...
    @property
    def content_hash(self) -> str: ...
    @property
    def destination(self) -> str: ...
    @property
    def source_versions(self) -> tuple[tuple[str, int], ...]: ...
    @property
    def state(self) -> EgressState: ...


class CaseView(Protocol):
    @property
    def id(self) -> str: ...


class EgressStore(Protocol):
    """What the egress use cases need from persistence."""

    def batch(self) -> AbstractContextManager[None]: ...

    def list_cases(self) -> Sequence[CaseView]: ...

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
    ) -> object: ...

    def get_staged(self, case_id: str, request_id: str) -> StagedView | None: ...

    def list_staged(self, case_id: str) -> Sequence[StagedView]: ...

    def set_staged_state(self, case_id: str, request_id: str, state: EgressState) -> None: ...

    def put_staged_history(self, case_id: str, history: Any) -> None: ...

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
    ) -> None: ...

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
    ) -> object: ...


# Builds the adapter's history record from keyword fields. The application layer
# does not know the adapter's record class.
HistoryFactory = Callable[..., Any]


@dataclass(frozen=True, slots=True)
class RecoveredSend:
    """A request found in ``sending`` after a restart and moved to ``uncertain``."""

    case_id: str
    request_id: str


@dataclass(frozen=True, slots=True)
class PrepareInput:
    content: str
    destination: str
    source_versions: Mapping[str, int]
    source_evidence_ids: Mapping[str, Sequence[str]]
    purpose: str
    data_tier: str
    identifier_categories: Sequence[str]


@dataclass(frozen=True, slots=True)
class Prepared:
    request_id: str
    staged: Staged


def _utc_now() -> datetime:
    return datetime.now(UTC)


class _ClaimingTransport:
    """Moves the request to ``sending`` in the store, then calls the real transport.

    The store refuses ``approved -> sending`` for a request that is no longer
    approved, so two concurrent sends cannot both reach the transport.
    """

    def __init__(self, store: EgressStore, case_id: str, request_id: str, inner: Transport) -> None:
        self._store = store
        self._case_id = case_id
        self._request_id = request_id
        self._inner = inner
        self.claimed = False

    def send(self, destination: str, content: str) -> str:
        self._store.set_staged_state(self._case_id, self._request_id, EgressState.SENDING)
        self.claimed = True
        return self._inner.send(destination, content)


class EgressFlow:
    """Prepare, approve, send and recover staged requests."""

    def __init__(
        self, store: EgressStore, *, history: HistoryFactory, clock: Clock = _utc_now
    ) -> None:
        self._store = store
        self._history = history
        self._clock = clock

    # --- prepare ---------------------------------------------------------------

    def prepare(
        self, case_id: str, data: PrepareInput, *, request_id: str | None = None
    ) -> Prepared:
        """drafted -> prepared. Stores the exact payload and its hash (R4.2).

        ``request_id`` is generated unless the caller names one (the CLI does). An id
        already used in this case is refused by the store.
        """
        request_id = request_id or secrets.token_urlsafe(18)
        staged = EgressRequest(request_id).prepare(
            data.content, data.destination, data.source_versions
        )
        with self._store.batch():
            self._store.save_staged(
                case_id,
                id=request_id,
                content=staged.content,
                content_hash=staged.content_hash,
                destination=staged.destination,
                source_versions=staged.source_versions,
                state=EgressState.PREPARED,
            )
            self._store.put_staged_history(
                case_id,
                self._history(
                    case_id=case_id,
                    request_id=request_id,
                    source_status="prepared",
                    purpose=data.purpose,
                    data_tier=data.data_tier,
                    identifier_categories=tuple(sorted(set(data.identifier_categories))),
                    prepared_at=self._clock().isoformat(),
                    source_evidence_ids=tuple(
                        (name, tuple(ids)) for name, ids in data.source_evidence_ids.items()
                    ),
                ),
            )
            self._store.append_audit(
                case_id,
                action=ACTION_PREPARE,
                actor=ACTOR,
                object_type="egress_request",
                object_id=request_id,
                content_hash=staged.content_hash,
            )
        return Prepared(request_id, staged)

    # --- approve ---------------------------------------------------------------

    def approve(
        self,
        case_id: str,
        request_id: str,
        *,
        presented_hash: str,
        reviewer: str | None,
        synthetic_auto_reason: str | None,
    ) -> None:
        """prepared -> approved, binding the hash the reviewer saw (R4.4).

        A wrong hash resets the request to ``drafted`` (shown as invalidated) and
        raises ``EgressApprovalError``. A request that is not ``prepared`` raises
        ``EgressStateError``. Approval never sends.
        """
        record = self._get(case_id, request_id)
        if record.state is not EgressState.PREPARED:
            raise EgressStateError("approve requires a prepared request")
        request = self._replay_prepared(record)
        try:
            # A malformed hash is a mismatch, never a crash in the constant-time compare.
            digest = presented_hash if _DIGEST_RE.fullmatch(presented_hash) else _NO_MATCH_DIGEST
            request.approve(digest, reviewer or SYNTHETIC_AUTO_REVIEWER)
        except EgressApprovalError:
            with self._store.batch():
                self._store.set_staged_state(case_id, request_id, EgressState.DRAFTED)
                self._store.append_audit(
                    case_id,
                    action=ACTION_INVALIDATE,
                    actor=ACTOR,
                    object_type="egress_request",
                    object_id=request_id,
                    value="hash_mismatch",
                )
            raise
        with self._store.batch():
            self._store.set_staged_state(case_id, request_id, EgressState.APPROVED)
            self._store.update_staged_history(
                case_id,
                request_id,
                approval_mode="human" if reviewer is not None else "synthetic_auto",
                reviewer=reviewer,
                approval_reason=synthetic_auto_reason,
                approved_at=self._clock().isoformat(),
            )
            self._store.append_audit(
                case_id,
                action=ACTION_APPROVE,
                actor=ACTOR,
                object_type="egress_request",
                object_id=request_id,
                content_hash=record.content_hash,
            )

    # --- send ------------------------------------------------------------------

    def send(
        self,
        case_id: str,
        request_id: str,
        *,
        transport: Transport,
        output_check: OutputCheck,
        transport_name: str,
    ) -> SendOutcome:
        """approved -> sending -> sent | uncertain | blocked, once (R4.4-R4.7).

        The hash of the stored content is recomputed before anything is sent. A
        mismatch resets the request to ``drafted`` and raises
        ``EgressHashMismatchError`` without calling the transport.
        """
        record = self._get(case_id, request_id)
        if record.state is not EgressState.APPROVED:
            raise EgressStateError("send requires an approved request")
        request = self._replay_prepared(record)
        try:
            request.approve(record.content_hash, SYNTHETIC_AUTO_REVIEWER)
        except EgressApprovalError:
            self._invalidate(case_id, request_id, "content_changed")
            raise EgressHashMismatchError("content changed after approval") from None
        claiming = _ClaimingTransport(self._store, case_id, request_id, transport)
        try:
            outcome = request.send(claiming, output_check)
        except EgressHashMismatchError:
            self._invalidate(case_id, request_id, "content_changed")
            raise
        if not claiming.claimed:
            # The store refused to enter ``sending`` (another send won, or the row
            # changed). The transport was not called, so nothing was delivered.
            raise SendNotClaimed("send requires an approved request")
        with self._store.batch():
            self._store.set_staged_state(case_id, request_id, outcome.state)
            if outcome.state is EgressState.SENT:
                self._store.update_staged_history(
                    case_id, request_id, sent_at=self._clock().isoformat()
                )
                self._store.append_audit(
                    case_id,
                    action=ACTION_SEND,
                    actor=ACTOR,
                    object_type="egress_request",
                    object_id=request_id,
                    content_hash=record.content_hash,
                    destination=transport_name,
                )
            elif outcome.state is EgressState.BLOCKED:
                self._store.append_audit(
                    case_id,
                    action=ACTION_OUTPUT_BLOCKED,
                    actor=ACTOR,
                    object_type="egress_request",
                    object_id=request_id,
                    content_hash=record.content_hash,
                    destination=transport_name,
                )
            else:
                self._store.append_audit(
                    case_id,
                    action=ACTION_UNCERTAIN,
                    actor=ACTOR,
                    object_type="egress_request",
                    object_id=request_id,
                    content_hash=record.content_hash,
                    destination=transport_name,
                )
        return outcome

    def verify_stored(self, case_id: str, request_id: str) -> None:
        """Raise ``EgressHashMismatchError`` if the stored content no longer matches its hash.

        Read-only: unlike ``send`` it changes no state, so a caller can refuse early.
        """
        record = self._get(case_id, request_id)
        try:
            self._replay_prepared(record).approve(record.content_hash, SYNTHETIC_AUTO_REVIEWER)
        except EgressApprovalError:
            raise EgressHashMismatchError("content changed after approval") from None

    # --- invalidation and recovery -----------------------------------------------

    def invalidate_unsent(self, case_id: str, request_ids: Sequence[str], reason: str) -> list[str]:
        """Reset prepared or approved requests to ``drafted``. Other states are left alone."""
        changed: list[str] = []
        for request_id in request_ids:
            record = self._store.get_staged(case_id, request_id)
            if record is None or record.state not in {EgressState.PREPARED, EgressState.APPROVED}:
                continue
            self._invalidate(case_id, request_id, reason)
            changed.append(request_id)
        return changed

    def recover_interrupted(self) -> list[RecoveredSend]:
        """Move every request left in ``sending`` to ``uncertain`` (R4.7). Idempotent."""
        recovered: list[RecoveredSend] = []
        for case in self._store.list_cases():
            for record in self._store.list_staged(case.id):
                if record.state is not EgressState.SENDING:
                    continue
                with self._store.batch():
                    self._store.set_staged_state(case.id, record.id, EgressState.UNCERTAIN)
                    self._store.append_audit(
                        case.id,
                        action=ACTION_RECOVERED,
                        actor=ACTOR,
                        object_type="egress_request",
                        object_id=record.id,
                        content_hash=record.content_hash,
                    )
                recovered.append(RecoveredSend(case.id, record.id))
        return recovered

    # --- helpers -----------------------------------------------------------------

    def _get(self, case_id: str, request_id: str) -> StagedView:
        record = self._store.get_staged(case_id, request_id)
        if record is None:
            raise EgressNotFound("egress request not found")
        return record

    @staticmethod
    def _replay_prepared(record: StagedView) -> EgressRequest:
        """Rebuild the domain request in ``prepared`` from the stored row."""
        request = EgressRequest(record.id)
        request.prepare(record.content, record.destination, dict(record.source_versions))
        return request

    def _invalidate(self, case_id: str, request_id: str, reason: str) -> None:
        with self._store.batch():
            self._store.set_staged_state(case_id, request_id, EgressState.DRAFTED)
            self._store.append_audit(
                case_id,
                action=ACTION_INVALIDATE,
                actor=ACTOR,
                object_type="egress_request",
                object_id=request_id,
                value=reason,
            )
