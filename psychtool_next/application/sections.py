"""Section use cases: ``StoreModelOutput`` and ``SaveSection`` (R5.2, R5.4).

Section rules come from ``domain.section``. Persistence goes through the
``SectionStore`` protocol, which the SQLite ``CaseStore`` satisfies; this module
never imports an adapter.

Audit actions are names (``section.store_model_output``, ``section.save``), never
text. The section row, its cited claims and its audit entry go through one store
call, ``save_section_with_audit``, which commits all of them or none.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final, Protocol

from psychtool_next.domain.section import (
    ReviewGate,
    SectionError,
    SectionState,
    draft_from_model_output,
)

ACTION_STORE_MODEL_OUTPUT: Final = "section.store_model_output"
ACTION_SAVE: Final = "section.save"
REASON_SOURCE_CLAIM_MISSING: Final = "source_claim_not_found"

Clock = Callable[[], datetime]


class StoredSection(Protocol):
    """Read side of a stored section row."""

    @property
    def id(self) -> str: ...
    @property
    def text(self) -> str: ...
    @property
    def saved(self) -> bool: ...
    @property
    def approval(self) -> bool: ...
    @property
    def reviewer(self) -> str | None: ...


class SectionStore(Protocol):
    """What the use cases need from persistence."""

    def get_section(self, case_id: str, key: str) -> StoredSection | None: ...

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
        review_gate: str = "standard",
        reviewer: str | None = None,
        claim_ids: Sequence[str] | None = None,
    ) -> object:
        """Write section, cited claims (``None`` keeps them) and audit entry, or nothing."""
        ...

    def get_claim(self, case_id: str, claim_id: str) -> object | None: ...


@dataclass(frozen=True)
class StoredDraft:
    """Result of ``StoreModelOutput``: the persisted state and the claims it cites."""

    state: SectionState
    source_claim_ids: tuple[str, ...]


def _utc_now() -> datetime:
    return datetime.now(UTC)


class SectionService:
    """Stores generated drafts and saves clinician text, each with an audit entry."""

    def __init__(self, store: SectionStore, *, clock: Clock = _utc_now) -> None:
        self._store = store
        self._clock = clock

    def store_model_output(
        self,
        case_id: str,
        key: str,
        text: str,
        *,
        source_claim_ids: Collection[str] = (),
        actor: str,
        review_gate: ReviewGate = "standard",
        content_types: frozenset[str] | None = None,
    ) -> StoredDraft:
        """Persist model output as an unsaved, unapproved draft (R5.2).

        Earlier text and its approval are replaced. Clinician-written sections
        raise ``GenerationRefused`` before anything is written. Every source
        claim must exist in this case, otherwise nothing is written.
        """
        state = draft_from_model_output(
            key, text, review_gate=review_gate, content_types=content_types
        )
        claim_ids = tuple(dict.fromkeys(source_claim_ids))
        for claim_id in claim_ids:
            if self._store.get_claim(case_id, claim_id) is None:
                raise SectionError(REASON_SOURCE_CLAIM_MISSING)
        self._write(
            case_id, state, action=ACTION_STORE_MODEL_OUTPUT, actor=actor, claim_ids=claim_ids
        )
        return StoredDraft(state=state, source_claim_ids=claim_ids)

    def save_section(
        self,
        case_id: str,
        key: str,
        text: str,
        *,
        actor: str,
        review_gate: ReviewGate = "standard",
    ) -> SectionState:
        """Persist ``text`` as saved and append one audit entry (R5.4).

        Changed text clears approval; the same text keeps it (domain rule).
        """
        existing = self._store.get_section(case_id, key)
        if existing is None:
            current = SectionState(key=key, review_gate=review_gate)
        else:
            current = SectionState(
                key=key,
                text=existing.text,
                saved=existing.saved,
                approved=existing.approval,
                reviewer=existing.reviewer,
                review_gate=review_gate,
            )
        state = current.edit(text).save()
        self._write(case_id, state, action=ACTION_SAVE, actor=actor, claim_ids=None)
        return state

    def _write(
        self,
        case_id: str,
        state: SectionState,
        *,
        action: str,
        actor: str,
        claim_ids: Sequence[str] | None,
    ) -> None:
        existing = self._store.get_section(case_id, state.key)
        self._store.save_section_with_audit(
            case_id,
            id=state.key if existing is None else existing.id,
            key=state.key,
            text=state.text,
            saved=state.saved,
            approval=state.approved,
            updated_at=self._clock().isoformat(),
            action=action,
            actor=actor,
            review_gate=state.review_gate,
            reviewer=state.reviewer,
            claim_ids=claim_ids,
        )
