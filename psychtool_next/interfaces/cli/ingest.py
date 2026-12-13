"""CLI ``material add`` and ``claims add``: the same use cases the server calls (R4.1, R10.6).

``add_material`` builds ``IngestUpload`` with the rebuilt screen and identifier
processor, so the order is always confirmation, validation, screen, identifier
processing, then the first store write. ``add_claim`` goes through the claim use
case, which refuses evidence ids that do not resolve inside the same case.

Every error is a fixed string from a closed vocabulary. Nothing here echoes a
file name, file content, a claim text or an exception message.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from psychtool_next.adapters.screening import LocalIdentifierProcessor, ProtectedContentScreen
from psychtool_next.adapters.store import CaseStore
from psychtool_next.adapters.store_uploads import StoreUploads, refresh_after_import
from psychtool_next.application import claims as claim_use_cases
from psychtool_next.application.ingest_upload import (
    MAX_UPLOAD_BYTES,
    IdentifierFinding,
    IngestUpload,
    UploadRejected,
    UploadRequest,
)
from psychtool_next.interfaces.cli.egress_flow import ACTOR

READ_FAILED: Final = "The file could not be read."
CASE_MISSING: Final = "case does not exist"


class IngestRefused(Exception):
    """A material or claim was refused. ``reason`` is an allowlisted code."""

    def __init__(self, reason: str, message: str) -> None:
        self.reason = reason
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class MaterialAdded:
    material_id: str
    version: int
    passage_count: int
    blocked_count: int
    evidence_count: int
    findings: tuple[IdentifierFinding, ...]

    def as_json(self) -> dict[str, object]:
        return {
            "material_id": self.material_id,
            "version": self.version,
            "passage_count": self.passage_count,
            "blocked_paragraphs": self.blocked_count,
            "evidence_count": self.evidence_count,
            "identifier_findings": [
                {"category": f.category, "label": f.label} for f in self.findings
            ],
            "requires_human_review": True,
        }


def _read_limited(path: Path) -> bytes:
    """Read at most one byte past the limit, so the use case can report ``too_large``."""
    try:
        with path.open("rb") as handle:
            return handle.read(MAX_UPLOAD_BYTES + 1)
    except OSError:
        raise IngestRefused("read_failed", READ_FAILED) from None


def add_material(
    store: CaseStore,
    case_id: str,
    file: Path,
    *,
    material_id: str,
    title: str,
    provider: str,
    date: str,
    kind: str = "case",
) -> MaterialAdded:
    """Validate, screen, mask-check, store, then extract evidence for one file."""
    case = store.get_case(case_id)
    if case is None:
        raise IngestRefused("case_missing", CASE_MISSING)
    data = _read_limited(file)
    use_case = IngestUpload(
        store=StoreUploads(store, actor=ACTOR),
        screen=ProtectedContentScreen(),
        identifiers=LocalIdentifierProcessor(store.list_known_names(case_id)),
    )
    try:
        result = use_case.execute(
            UploadRequest(
                case_id=case_id,
                material_id=material_id,
                filename=file.name,
                data=data,
                title=title,
                provider=provider,
                date=date,
                case_synthetic_confirmed=case.synthetic_confirmed_at is not None,
                kind=kind,
            )
        )
    except UploadRejected as error:
        raise IngestRefused(error.reason, str(error)) from None
    refresh_after_import(store, case_id, result.material_id, actor=ACTOR)
    version = store.get_material(case_id, result.material_id)
    evidence = [
        e
        for e in store.list_evidence(case_id)
        if e.material_id == result.material_id
        and version is not None
        and e.material_version == version.version
        and e.status == "active"
    ]
    return MaterialAdded(
        material_id=result.material_id,
        version=result.version,
        passage_count=result.passage_count,
        blocked_count=result.blocked_count,
        evidence_count=len(evidence),
        findings=result.findings,
    )


def add_claim(
    store: CaseStore,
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
) -> str:
    """Accept one claim through the claim use case. Returns the claim id."""
    if store.get_case(case_id) is None:
        raise IngestRefused("case_missing", CASE_MISSING)
    try:
        suggestion = claim_use_cases.build_suggestion(
            store,
            case_id,
            material_id=material_id,
            passage_id=passage_id,
            provider_role=provider_role,
            observation_setting=observation_setting,
            evidence_ids=evidence_ids,
            text=text,
            category=category,
            topic=topic,
            event_time=event_time,
        )
        return claim_use_cases.accept_claim(store, case_id, suggestion, actor=ACTOR)
    except claim_use_cases.ClaimRejected as error:
        raise IngestRefused(error.reason, str(error)) from None
