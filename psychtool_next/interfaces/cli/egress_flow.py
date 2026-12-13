"""CLI egress commands: prepare, approve and send as three separate steps (R4.2-R4.7).

The state machine, hash binding, one-shot send and audit rows live in the
application ``EgressFlow``; this module only adds what is specific to the CLI:
argument checks, the offline fake transport, the ``ProfilePolicy`` check before any
transport is chosen, and storing the reply as an unsaved section draft. ``http``
and ``vertex`` come from ``psychtool_next.adapters.transports`` and are checked
for readiness (policy, endpoint, token) before the send is claimed.

Messages are fixed strings. They never contain request content or ids.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from psychtool_next.adapters.store import CaseStore, StagedHistoryRecord, StagedRequestRecord
from psychtool_next.adapters.transports import (
    TransportRefused,
    UnknownTransport,
    build_transport,
    preflight,
)
from psychtool_next.application.egress_flow import (
    EgressFlow,
    EgressNotFound,
    SendNotClaimed,
)
from psychtool_next.application.egress_request import (
    REASON_PROTECTED,
    RequestRefused,
    build_prepare_input,
)
from psychtool_next.application.sections import SectionService
from psychtool_next.domain.egress import (
    EgressApprovalError,
    EgressError,
    EgressHashMismatchError,
    EgressState,
    EgressStateError,
    Staged,
    Transport,
)
from psychtool_next.domain.profile_policy import Rejected, check
from psychtool_next.domain.section import is_clinician_authored
from psychtool_next.interfaces.cli.settings import Settings

ACTOR: Final = "cli"
REVIEWER_RE: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")
SECTION_KEY_RE: Final = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
FAKE_REPLY: Final = "Offline fake transport reply. This is a placeholder draft, not a model output."
PURPOSE: Final = "section_generation"

# A minimal output gate: obvious identifier shapes only. It is not a full
# identifier processor and does not make an output safe.
_OUTPUT_PATTERNS: Final = {
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    "phone": re.compile(r"(?<!\d)(?:\+?\d[\s().-]?){10,}(?!\d)"),
    "ssn": re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"),
}


class EgressRefused(Exception):
    """A step was refused. ``str(exc)`` is a fixed message."""


class FakeTransport:
    """Offline transport: returns a fixed reply and never opens a socket."""

    def send(self, destination: str, content: str) -> str:
        return FAKE_REPLY


def basic_output_check(text: str) -> Sequence[str]:
    return sorted(name for name, pattern in _OUTPUT_PATTERNS.items() if pattern.search(text))


def _flow(store: CaseStore) -> EgressFlow:
    return EgressFlow(store, history=lambda **fields: StagedHistoryRecord(**fields))


def _policy_gate(settings: Settings, destination: str) -> None:
    verdict = check(settings.profile, settings.transport, destination)
    if isinstance(verdict, Rejected):
        raise EgressRefused(f"endpoint refused by profile policy ({verdict.reason})")


def select_transport(settings: Settings) -> Transport:
    """Pick the transport after the policy check. ``fake`` is the offline default."""
    if settings.transport == "fake":
        return FakeTransport()
    try:
        return build_transport(settings.transport, profile=settings.profile)
    except UnknownTransport:
        raise EgressRefused(f"transport '{settings.transport}' is not available") from None


def prepare_request(
    store: CaseStore,
    settings: Settings,
    case_id: str,
    request_id: str,
    claim_ids: Sequence[str],
    instructions: str,
) -> Staged:
    """drafted -> prepared. Stores the exact content, destination and hash."""
    if not claim_ids:
        raise EgressRefused("at least one claim id is required")
    destination = settings.destination
    _policy_gate(settings, destination)
    claims = []
    for claim_id in dict.fromkeys(claim_ids):
        claim = store.get_claim(case_id, claim_id)
        if claim is None:
            raise EgressRefused("a cited claim does not exist in this case")
        claims.append(claim)
    try:
        data = build_prepare_input(
            claims=claims,
            quotes={e.id: e.quote for e in store.list_evidence(case_id)},
            instructions=instructions.strip(),
            known_names=store.list_known_names(case_id),
            model=settings.model,
            destination=destination,
            purpose=PURPOSE,
            data_tier="real" if settings.profile == "real" else "synthetic",
        )
    except RequestRefused as refused:
        if refused.reason == REASON_PROTECTED:
            raise EgressRefused(
                "the source material could not be used (protected content)"
            ) from None
        raise EgressRefused("the request could not be built (identifiers remain)") from None
    prepared = _flow(store).prepare(case_id, data, request_id=request_id)
    return prepared.staged


def _load(store: CaseStore, case_id: str, request_id: str) -> StagedRequestRecord:
    record = store.get_staged(case_id, request_id)
    if record is None:
        raise EgressRefused("no such staged request in this case")
    return record


def show_request(store: CaseStore, case_id: str, request_id: str) -> StagedRequestRecord:
    return _load(store, case_id, request_id)


def approve_request(
    store: CaseStore, case_id: str, request_id: str, presented_hash: str, reviewer: str
) -> None:
    """prepared -> approved, bound to the hash the reviewer saw. Never sends."""
    if not REVIEWER_RE.fullmatch(reviewer):
        raise EgressRefused("reviewer must be a short id (letters, digits, . _ : -)")
    record = _load(store, case_id, request_id)
    if record.state is not EgressState.PREPARED:
        raise EgressRefused(f"approve requires a prepared request (state: {record.state.value})")
    try:
        _flow(store).approve(
            case_id,
            request_id,
            presented_hash=presented_hash,
            reviewer=reviewer,
            synthetic_auto_reason=None,
        )
    except EgressApprovalError:
        raise EgressRefused("approval rejected: hash does not match; request reset") from None
    except EgressNotFound:
        raise EgressRefused("no such staged request in this case") from None
    except EgressStateError:
        raise EgressRefused("approve requires a prepared request") from None


@dataclass(frozen=True, slots=True)
class SendResult:
    state: EgressState
    text: str | None
    blocked_categories: tuple[str, ...]
    stored: bool


def send_request(
    store: CaseStore,
    settings: Settings,
    case_id: str,
    request_id: str,
    section_key: str,
    *,
    transport: Transport | None = None,
) -> SendResult:
    """approved -> sending -> sent | uncertain | blocked. A second send is refused."""
    if not SECTION_KEY_RE.fullmatch(section_key):
        raise EgressRefused("section key must be lowercase letters, digits and underscores")
    if is_clinician_authored(section_key):
        raise EgressRefused("this section is written by the clinician and is not generated")
    record = _load(store, case_id, request_id)
    if record.state is not EgressState.APPROVED:
        raise EgressRefused(f"send requires an approved request (state: {record.state.value})")
    _policy_gate(settings, record.destination)
    chosen = transport if transport is not None else select_transport(settings)
    try:
        preflight(chosen, record.destination)
    except TransportRefused as refused:
        raise EgressRefused(f"transport refused before sending ({refused.reason})") from None
    flow = _flow(store)
    try:
        # Refuse a tampered row up front and leave it as it is.
        flow.verify_stored(case_id, request_id)
        outcome = flow.send(
            case_id,
            request_id,
            transport=chosen,
            output_check=basic_output_check,
            transport_name=settings.transport,
        )
    except EgressHashMismatchError:
        raise EgressRefused("stored request does not match its hash") from None
    except EgressNotFound:
        raise EgressRefused("no such staged request in this case") from None
    except (EgressError, SendNotClaimed):
        raise EgressRefused("send requires an approved request") from None
    if outcome.state is not EgressState.SENT or outcome.text is None:
        return SendResult(outcome.state, None, outcome.blocked_categories, stored=False)
    try:
        SectionService(store).store_model_output(case_id, section_key, outcome.text, actor=ACTOR)
    except Exception:
        # Sent text is never discarded because storing it failed (CODING_STANDARDS).
        return SendResult(outcome.state, outcome.text, (), stored=False)
    return SendResult(outcome.state, outcome.text, (), stored=True)
