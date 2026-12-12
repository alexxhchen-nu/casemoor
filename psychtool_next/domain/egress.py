"""Egress state machine (R4.2-R4.7).

``drafted -> prepared -> approved -> sending -> sent | uncertain | blocked``.
Prepare, approve and send are three separate calls; approval never sends.
``sent``, ``uncertain`` and ``blocked`` are terminal: nothing leaves them, so
a request can never return to ``sending``.

Pure code: no I/O, no clock, no imports from outer layers. The transport and
the output check are passed in. Legacy behaviour preserved from
``psychtool/gateway/client.py`` and ``psychtool/core/egress.py``: a wrong
approval hash invalidates the request, a transport failure keeps the request
unsendable (no replay), and output that fails the identifier gate is withheld.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class EgressState(StrEnum):
    DRAFTED = "drafted"
    PREPARED = "prepared"
    APPROVED = "approved"
    SENDING = "sending"
    SENT = "sent"
    UNCERTAIN = "uncertain"
    BLOCKED = "blocked"


TERMINAL_STATES: frozenset[EgressState] = frozenset(
    {EgressState.SENT, EgressState.UNCERTAIN, EgressState.BLOCKED}
)


class EgressError(Exception):
    """Base class. Messages are fixed strings and never echo content."""


class EgressStateError(EgressError):
    """The action is not allowed in the current state (includes terminal states)."""


class EgressApprovalError(EgressError):
    """The approval hash does not match the staged content; approval is invalidated."""


class EgressHashMismatchError(EgressError):
    """Current content differs from the approved hash; the request was reset to drafted."""


class Transport(Protocol):
    """Delivers ``content`` to ``destination`` and returns the reply text."""

    def send(self, destination: str, content: str) -> str: ...


class DeliveryUncertainError(Exception):
    """Raised by a transport on timeout or any ambiguous delivery outcome."""


# Every legal state change. A reset to drafted (wrong hash, edited content) is legal
# from prepared and approved. Nothing leaves a terminal state; sending is entered
# only from approved.
ALLOWED_TRANSITIONS: Mapping[EgressState, frozenset[EgressState]] = {
    EgressState.DRAFTED: frozenset({EgressState.PREPARED}),
    EgressState.PREPARED: frozenset({EgressState.APPROVED, EgressState.DRAFTED}),
    EgressState.APPROVED: frozenset({EgressState.SENDING, EgressState.DRAFTED}),
    EgressState.SENDING: frozenset({EgressState.SENT, EgressState.UNCERTAIN, EgressState.BLOCKED}),
    EgressState.SENT: frozenset(),
    EgressState.UNCERTAIN: frozenset(),
    EgressState.BLOCKED: frozenset(),
}

# Fixed category reported when the output check itself fails.
OUTPUT_CHECK_FAILED = "output_check_failed"


def can_transition(source: EgressState, target: EgressState) -> bool:
    """True when the state machine allows ``source -> target``."""
    return target in ALLOWED_TRANSITIONS[source]


# Returns the blocked identifier categories found in model output (empty = clean).
OutputCheck = Callable[[str], Sequence[str]]


def content_hash(content: str) -> str:
    """Lowercase hex sha256 of the UTF-8 bytes of ``content``."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Staged:
    """What a reviewer sees: the exact payload, where it goes, and its hash."""

    content: str
    destination: str
    source_versions: tuple[tuple[str, int], ...]
    content_hash: str


@dataclass(frozen=True)
class SendOutcome:
    """Result of a send that reached the transport.

    ``text`` is set only when the state is ``sent``. ``blocked_categories`` is
    set only when the state is ``blocked``.
    """

    state: EgressState
    text: str | None = None
    blocked_categories: tuple[str, ...] = ()


class EgressRequest:
    """One egress request and its state."""

    def __init__(self, request_id: str) -> None:
        self.request_id = request_id
        self._state = EgressState.DRAFTED
        self._content = ""
        self._staged: Staged | None = None
        self._approved_hash: str | None = None
        self._reviewer: str | None = None

    @property
    def state(self) -> EgressState:
        return self._state

    @property
    def staged(self) -> Staged | None:
        return self._staged

    @property
    def approved_hash(self) -> str | None:
        return self._approved_hash

    @property
    def reviewer(self) -> str | None:
        return self._reviewer

    @property
    def current_content(self) -> str:
        return self._content

    def prepare(
        self,
        content: str,
        destination: str,
        source_versions: Mapping[str, int],
    ) -> Staged:
        """drafted -> prepared. Fixes the exact content and its hash."""
        if self._state is not EgressState.DRAFTED:
            raise EgressStateError("prepare requires a drafted request")
        staged = Staged(
            content=content,
            destination=destination,
            source_versions=tuple(sorted(source_versions.items())),
            content_hash=content_hash(content),
        )
        self._content = content
        self._staged = staged
        self._approved_hash = None
        self._reviewer = None
        self._state = EgressState.PREPARED
        return staged

    def edit_content(self, content: str) -> None:
        """Change the working content after prepare. The state is not touched here.

        The change is caught by the hash check in :meth:`send` (R4.5).
        """
        if self._state not in {EgressState.PREPARED, EgressState.APPROVED}:
            raise EgressStateError("content can only be edited while prepared or approved")
        self._content = content

    def approve(self, presented_hash: str, reviewer: str) -> None:
        """prepared -> approved, binding the hash the reviewer saw.

        A hash that differs from the staged hash, or content edited since
        prepare, invalidates the request: it returns to drafted and needs a
        new prepare. Approval never sends.
        """
        if self._state is not EgressState.PREPARED or self._staged is None:
            raise EgressStateError("approve requires a prepared request")
        staged_hash = self._staged.content_hash
        if not (
            hmac.compare_digest(presented_hash, staged_hash)
            and hmac.compare_digest(content_hash(self._content), staged_hash)
        ):
            self._reset_to_drafted()
            raise EgressApprovalError("approval rejected")
        self._approved_hash = staged_hash
        self._reviewer = reviewer
        self._state = EgressState.APPROVED

    def send(self, transport: Transport, output_check: OutputCheck) -> SendOutcome:
        """approved -> sending -> sent | uncertain | blocked.

        The hash of the current content is recomputed here and must equal the
        approved hash; otherwise the request is reset to drafted and the
        transport is not called. Any transport failure, or a timeout, leaves
        the request ``uncertain`` (no replay). Output that fails
        ``output_check``, or an ``output_check`` that raises, leaves it ``blocked`` and
        the text is withheld.
        """
        if self._state is not EgressState.APPROVED or self._staged is None:
            raise EgressStateError("send requires an approved request")
        approved = self._approved_hash
        if approved is None or not hmac.compare_digest(content_hash(self._content), approved):
            self._reset_to_drafted()
            raise EgressHashMismatchError("content changed after approval")

        self._state = EgressState.SENDING
        try:
            reply = transport.send(self._staged.destination, self._content)
        except Exception:
            # Delivery may have happened before the failure, so never allow a replay.
            self._state = EgressState.UNCERTAIN
            return SendOutcome(EgressState.UNCERTAIN)

        try:
            categories = tuple(sorted(set(output_check(reply))))
        except Exception:
            # An output that could not be checked is withheld, never released.
            self._state = EgressState.BLOCKED
            return SendOutcome(EgressState.BLOCKED, blocked_categories=(OUTPUT_CHECK_FAILED,))
        if categories:
            self._state = EgressState.BLOCKED
            return SendOutcome(EgressState.BLOCKED, blocked_categories=categories)
        self._state = EgressState.SENT
        return SendOutcome(EgressState.SENT, text=reply)

    def _reset_to_drafted(self) -> None:
        self._approved_hash = None
        self._reviewer = None
        self._staged = None
        self._state = EgressState.DRAFTED
