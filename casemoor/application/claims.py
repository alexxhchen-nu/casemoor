"""Claim use case: accept one claim built on evidence ids of the same case (R4.1, R10.6).

The server route and the CLI both call :func:`accept_claim`, so a claim is
checked and stored the same way from either. The store comes in through a
Protocol, so this layer imports no adapter.

Checks, in order, each a fixed ``ClaimRejected`` reason that never echoes input:

* the source material exists and its version is still current;
* the source passage exists and its text is unchanged;
* the claim id is the derived id and the record time is the material date;
* every evidence id is non-empty and belongs to this case and this material
  version (an id from another case does not resolve);
* the claim does not exist yet.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from typing import Any, Final, Protocol

SOURCE_CHANGED: Final = "source_changed"
ID_MISMATCH: Final = "id_mismatch"
RECORD_TIME_MISMATCH: Final = "record_time_mismatch"
INVALID_EVIDENCE: Final = "invalid_evidence_ids"
CLAIM_EXISTS: Final = "claim_exists"
UNKNOWN_ROLE: Final = "unknown_provider_role"
UNKNOWN_MATERIAL: Final = "unknown_material"

CLAIM_MESSAGES: Final[Mapping[str, str]] = {
    SOURCE_CHANGED: "The source changed. Reload the material and try again.",
    ID_MISMATCH: "The claim id does not match its source.",
    RECORD_TIME_MISMATCH: "The record time does not match the material date.",
    INVALID_EVIDENCE: "Every claim needs evidence ids that belong to this case and material.",
    CLAIM_EXISTS: "This claim already exists.",
    UNKNOWN_ROLE: "The provider role is not one of the allowed values.",
    UNKNOWN_MATERIAL: "The material does not exist in this case.",
}
PROVIDER_ROLES: Final = frozenset({"self_report", "other_report", "clinician_interpretation"})


class ClaimRejected(ValueError):
    """A claim was refused. ``str(exc)`` is the fixed message for ``reason``."""

    def __init__(self, reason: str) -> None:
        if reason not in CLAIM_MESSAGES:
            raise ValueError("unknown claim rejection reason")
        self.reason = reason
        super().__init__(CLAIM_MESSAGES[reason])


class _Material(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def version(self) -> int: ...
    @property
    def date(self) -> str: ...


class _Paragraph(Protocol):
    @property
    def passage_id(self) -> str: ...
    @property
    def text(self) -> str: ...


class _Evidence(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def material_id(self) -> str: ...
    @property
    def material_version(self) -> int: ...


class ClaimStore(Protocol):
    """What the claim use cases need from the case store."""

    def get_material(self, case_id: str, material_id: str) -> _Material | None: ...

    def list_paragraphs(
        self, case_id: str, material_id: str, version: int | None = None
    ) -> Sequence[_Paragraph]: ...

    def list_evidence(self, case_id: str) -> Sequence[_Evidence]: ...

    def get_claim(self, case_id: str, claim_id: str) -> object | None: ...

    def batch(self) -> AbstractContextManager[None]: ...

    def add_claim(
        self,
        case_id: str,
        *,
        id: str,
        material_id: str,
        span: tuple[int, int],
        text: str,
        status: str,
        material_version: int | None = None,
        passage_id: str | None = None,
        provider_role: str = "",
        observation_setting: str = "",
        record_time: str = "",
        event_time: str | None = None,
        category: str = "",
        topic: str = "",
        evidence_ids: Sequence[str] = (),
    ) -> object: ...

    def append_audit(
        self,
        case_id: str,
        *,
        action: str,
        actor: str,
        object_type: str | None = None,
        object_id: str | None = None,
    ) -> object: ...


def claim_id_for(material_id: str, version: int, passage_id: str) -> str:
    return f"{material_id}-v{version}-{passage_id}"


def build_suggestion(
    store: ClaimStore,
    case_id: str,
    *,
    material_id: str,
    passage_id: str,
    provider_role: str,
    observation_setting: str,
    evidence_ids: Sequence[str],
    text: str | None = None,
    category: str = "source_statement",
    topic: str = "general",
    event_time: str | None = None,
) -> dict[str, Any]:
    """Build the suggestion mapping the server accepts, from stored material.

    The source text, record time, version and id are read from the store, so the
    caller supplies only what a clinician decides. Raises ``ClaimRejected``.
    """
    if provider_role not in PROVIDER_ROLES:
        raise ClaimRejected(UNKNOWN_ROLE)
    material = store.get_material(case_id, material_id)
    if material is None:
        raise ClaimRejected(UNKNOWN_MATERIAL)
    paragraph = next(
        (
            p
            for p in store.list_paragraphs(case_id, material.id, material.version)
            if p.passage_id == passage_id
        ),
        None,
    )
    if paragraph is None:
        raise ClaimRejected(SOURCE_CHANGED)
    return {
        "id": claim_id_for(material.id, material.version, paragraph.passage_id),
        "source_document_id": material.id,
        "source_version": material.version,
        "source_passage_id": paragraph.passage_id,
        "source_text": paragraph.text,
        "text": paragraph.text if text is None else text,
        "provider_role": provider_role,
        "observation_setting": observation_setting,
        "record_time": material.date,
        "event_time": event_time,
        "category": category,
        "topic": topic,
        "evidence_ids": list(evidence_ids),
    }


def accept_claim(
    store: ClaimStore, case_id: str, suggestion: Mapping[str, Any], *, actor: str
) -> str:
    """Store an accepted suggestion as a pending claim and return its id.

    Raises ``ClaimRejected`` for any mismatch. Nothing is written on a refusal.
    """
    material = store.get_material(case_id, str(suggestion["source_document_id"]))
    if material is None or material.version != suggestion["source_version"]:
        raise ClaimRejected(SOURCE_CHANGED)
    paragraph = next(
        (
            p
            for p in store.list_paragraphs(case_id, material.id, material.version)
            if p.passage_id == suggestion["source_passage_id"]
        ),
        None,
    )
    if paragraph is None or paragraph.text != suggestion["source_text"]:
        raise ClaimRejected(SOURCE_CHANGED)
    if suggestion["id"] != claim_id_for(material.id, material.version, paragraph.passage_id):
        raise ClaimRejected(ID_MISMATCH)
    if suggestion["record_time"] != material.date:
        raise ClaimRejected(RECORD_TIME_MISMATCH)
    evidence_ids = list(suggestion["evidence_ids"])
    known_ids = {
        e.id
        for e in store.list_evidence(case_id)
        if e.material_id == material.id and e.material_version == material.version
    }
    if not evidence_ids or any(i not in known_ids for i in evidence_ids):
        raise ClaimRejected(INVALID_EVIDENCE)
    if store.get_claim(case_id, suggestion["id"]) is not None:
        raise ClaimRejected(CLAIM_EXISTS)
    with store.batch():
        store.add_claim(
            case_id,
            id=suggestion["id"],
            material_id=material.id,
            material_version=material.version,
            passage_id=paragraph.passage_id,
            span=(0, len(suggestion["text"])),
            text=suggestion["text"],
            status="pending",
            provider_role=suggestion["provider_role"],
            observation_setting=suggestion["observation_setting"],
            record_time=suggestion["record_time"],
            event_time=suggestion.get("event_time"),
            category=suggestion["category"],
            topic=suggestion["topic"],
            evidence_ids=evidence_ids,
        )
        store.append_audit(
            case_id,
            action="claim.accept",
            actor=actor,
            object_type="claim",
            object_id=suggestion["id"],
        )
    return str(suggestion["id"])
