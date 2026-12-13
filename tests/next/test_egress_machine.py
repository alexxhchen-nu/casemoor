"""Example tests for the egress state machine (R4.2-R4.7). Property tests are task 4.2."""

from __future__ import annotations

import pytest

from psychtool_next.domain.egress import (
    TERMINAL_STATES,
    DeliveryUncertainError,
    EgressApprovalError,
    EgressHashMismatchError,
    EgressRequest,
    EgressState,
    EgressStateError,
    content_hash,
)


class SpyTransport:
    def __init__(self, reply: str = "ok", error: Exception | None = None) -> None:
        self.calls: list[tuple[str, str]] = []
        self.reply = reply
        self.error = error

    def send(self, destination: str, content: str) -> str:
        self.calls.append((destination, content))
        if self.error is not None:
            raise self.error
        return self.reply


def _clean(_text: str) -> list[str]:
    return []


def _approved() -> EgressRequest:
    req = EgressRequest("r1")
    staged = req.prepare("hello", "local", {"claim-1": 2})
    req.approve(staged.content_hash, "reviewer")
    return req


def test_prepare_exposes_exact_content_destination_versions_and_hash() -> None:
    req = EgressRequest("r1")
    staged = req.prepare("hello", "local", {"b": 1, "a": 2})
    assert req.state is EgressState.PREPARED
    assert staged.content == "hello"
    assert staged.destination == "local"
    assert staged.source_versions == (("a", 2), ("b", 1))
    assert staged.content_hash == content_hash("hello")


def test_approve_leaves_request_approved_not_sent() -> None:
    assert _approved().state is EgressState.APPROVED


def test_send_delivers_exactly_the_approved_content_once() -> None:
    transport = SpyTransport("reply")
    req = _approved()
    outcome = req.send(transport, _clean)
    assert outcome.state is EgressState.SENT
    assert outcome.text == "reply"
    assert transport.calls == [("local", "hello")]
    with pytest.raises(EgressStateError):
        req.send(transport, _clean)
    assert len(transport.calls) == 1


def test_send_without_approval_is_refused() -> None:
    transport = SpyTransport()
    req = EgressRequest("r1")
    req.prepare("hello", "local", {})
    with pytest.raises(EgressStateError):
        req.send(transport, _clean)
    assert transport.calls == []


def test_content_changed_after_approval_resets_to_drafted_without_sending() -> None:
    transport = SpyTransport()
    req = _approved()
    req.edit_content("hello, edited")
    with pytest.raises(EgressHashMismatchError):
        req.send(transport, _clean)
    assert req.state is EgressState.DRAFTED
    assert req.approved_hash is None
    assert transport.calls == []
    with pytest.raises(EgressStateError):
        req.send(transport, _clean)


def test_new_prepare_after_reset_requires_fresh_approval() -> None:
    transport = SpyTransport()
    req = _approved()
    req.edit_content("changed")
    with pytest.raises(EgressHashMismatchError):
        req.send(transport, _clean)
    staged = req.prepare("changed", "local", {})
    with pytest.raises(EgressStateError):
        req.send(transport, _clean)
    req.approve(staged.content_hash, "reviewer")
    assert req.send(transport, _clean).state is EgressState.SENT
    assert transport.calls == [("local", "changed")]


def test_wrong_approval_hash_invalidates_the_request() -> None:
    req = EgressRequest("r1")
    req.prepare("hello", "local", {})
    with pytest.raises(EgressApprovalError):
        req.approve("0" * 64, "reviewer")
    assert req.state is EgressState.DRAFTED


@pytest.mark.parametrize("error", [TimeoutError(), DeliveryUncertainError(), RuntimeError()])
def test_transport_failure_is_uncertain_and_not_resendable(error: Exception) -> None:
    transport = SpyTransport(error=error)
    req = _approved()
    outcome = req.send(transport, _clean)
    assert outcome.state is EgressState.UNCERTAIN
    assert outcome.text is None
    with pytest.raises(EgressStateError):
        req.send(transport, _clean)
    assert len(transport.calls) == 1


def test_blocked_output_is_withheld_and_terminal() -> None:
    transport = SpyTransport("call 312-555-0142")
    req = _approved()
    outcome = req.send(transport, lambda _t: ["telephone", "email", "telephone"])
    assert outcome.state is EgressState.BLOCKED
    assert outcome.text is None
    assert outcome.blocked_categories == ("email", "telephone")
    with pytest.raises(EgressStateError):
        req.send(transport, _clean)
    assert len(transport.calls) == 1


def test_terminal_states_are_exactly_sent_uncertain_blocked() -> None:
    assert {EgressState.SENT, EgressState.UNCERTAIN, EgressState.BLOCKED} == TERMINAL_STATES


def test_output_check_that_raises_ends_blocked_and_withholds_text() -> None:
    def broken(_text: str) -> list[str]:
        raise RuntimeError("checker down")

    transport = SpyTransport("reply")
    req = _approved()
    outcome = req.send(transport, broken)
    assert outcome.state is EgressState.BLOCKED
    assert outcome.text is None
    assert req.state is EgressState.BLOCKED
    with pytest.raises(EgressStateError):
        req.send(transport, _clean)
    assert len(transport.calls) == 1
