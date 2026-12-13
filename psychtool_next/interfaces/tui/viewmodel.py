"""Pure view model for the dashboard (R7). No textual import, so it is testable alone.

Reads one case from the v2 store and shapes it into plain rows. Only the claim
status change writes, and it goes through ``CaseStore.set_claim_status``.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Final

from psychtool_next.adapters.store import CaseStore

CLAIM_STATUSES: Final = ("pending", "verified", "conflict-viewed")
NO_DRAFTS: Final = "（无草稿）"  # noqa: RUF001


@dataclass(frozen=True, slots=True)
class ClaimRow:
    id: str
    status: str
    role: str
    text: str


@dataclass(frozen=True, slots=True)
class SectionRow:
    key: str
    state: str
    text: str


@dataclass(frozen=True, slots=True)
class StagedRow:
    id: str
    state: str
    destination: str
    short_hash: str


@dataclass(frozen=True, slots=True)
class DashboardModel:
    case_id: str
    case_name: str
    claims: tuple[ClaimRow, ...]
    sections: tuple[SectionRow, ...]
    staged: tuple[StagedRow, ...]

    @property
    def summary(self) -> dict[str, object]:
        """Counts for the review tab and the ``review`` command."""
        by_status = Counter(c.status for c in self.claims)
        by_section = Counter(s.state for s in self.sections)
        by_staged = Counter(r.state for r in self.staged)
        return {
            "case_id": self.case_id,
            "claims": dict(sorted(by_status.items())),
            "claims_unverified": sum(n for s, n in by_status.items() if s != "verified"),
            "sections": dict(sorted(by_section.items())),
            "staged_requests": dict(sorted(by_staged.items())),
        }

    @property
    def drafts_text(self) -> str:
        open_ = [s for s in self.sections if s.state != "approved"]
        if not open_:
            return NO_DRAFTS
        return "\n\n".join(f"[{s.key}] ({s.state})\n{s.text}" for s in open_)


def section_state(*, saved: bool, approval: bool) -> str:
    """Name the section state for display: approved, saved or unsaved draft."""
    if approval:
        return "approved"
    return "saved" if saved else "unsaved draft"


def load_dashboard(store: CaseStore, case_id: str) -> DashboardModel | None:
    case = store.get_case(case_id)
    if case is None:
        return None
    return DashboardModel(
        case_id=case.id,
        case_name=case.name,
        claims=tuple(
            ClaimRow(c.id, c.status, c.provider_role, c.text) for c in store.list_claims(case_id)
        ),
        sections=tuple(
            SectionRow(s.key, section_state(saved=s.saved, approval=s.approval), s.text)
            for s in store.list_sections(case_id)
        ),
        staged=tuple(
            StagedRow(r.id, r.state.value, r.destination, r.content_hash[:12])
            for r in store.list_staged(case_id)
        ),
    )


def set_claim_status(store: CaseStore, case_id: str, claim_id: str, status: str) -> None:
    if status not in CLAIM_STATUSES:
        raise ValueError("unknown claim status")
    store.set_claim_status(case_id, claim_id, status)
    store.append_audit(
        case_id,
        action="claim.set_status",
        actor="dash",
        object_type="claim",
        object_id=claim_id,
        value=status,
    )
