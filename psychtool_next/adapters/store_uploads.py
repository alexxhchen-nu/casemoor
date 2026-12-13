"""Persistence for ingested material, and evidence extraction after an import.

``StoreUploads`` is the ``UploadStore`` of ``IngestUpload`` over the case store.
Originals are stored; masking is applied at egress. The server and the CLI use
the same code and differ only in the audit ``actor``. Audit rows carry names,
ids and digests only.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import fields

from psychtool_next.adapters.store import CaseStore, EvidenceRecord, NewEvidence, NewParagraph
from psychtool_next.application.ingest_upload import ProcessedMaterial
from psychtool_next.domain.categorize import RULES_VERSION
from psychtool_next.domain.extract import extract_candidates

logger = logging.getLogger("psychtool")

__all__ = ["StoreUploads", "as_new_evidence", "refresh_after_import", "refresh_evidence"]


class StoreUploads:
    """``UploadStore`` over the case store."""

    def __init__(self, store: CaseStore, *, actor: str) -> None:
        self._store = store
        self._actor = actor

    def persist_material(self, case_id: str, material: ProcessedMaterial) -> int:
        versions = self._store.list_material_versions(case_id, material.material_id)
        version = max((v.version for v in versions), default=0) + 1
        text_hash = hashlib.sha256("\n\n".join(material.passages).encode("utf-8")).hexdigest()
        with self._store.batch():
            self._store.add_material(
                case_id,
                id=material.material_id,
                version=version,
                kind=material.kind,
                text_hash=text_hash,
                title=material.title,
                provider=material.provider,
                date=material.date,
                paragraphs=[NewParagraph(text=p) for p in material.passages],
            )
            self._store.append_audit(
                case_id,
                action="material.import",
                actor=self._actor,
                object_type="material",
                object_id=material.material_id,
                content_hash=text_hash,
                item_count=len(material.passages),
            )
        return version

    def record_protected_block(
        self, case_id: str, material_id: str, blocked_hash: str, blocked_count: int
    ) -> None:
        self._store.append_audit(
            case_id,
            action="material.protected_blocked",
            actor=self._actor,
            object_type="material",
            object_id=material_id,
            content_hash=blocked_hash or None,
            item_count=blocked_count,
        )


def as_new_evidence(record: EvidenceRecord, **changes: object) -> NewEvidence:
    values = {f.name: getattr(record, f.name) for f in fields(NewEvidence)}
    values.update(changes)
    return NewEvidence(**values)


def refresh_evidence(
    store: CaseStore, case_id: str, *, actor: str, material_ids: set[str] | None = None
) -> tuple[dict[str, int], int]:
    """Recompute evidence for current case materials. Idempotent.

    A clinician's category and role choices are never overwritten. Rows the rules
    no longer produce become ``superseded`` instead of being deleted. Dimension
    lists are never evidence sources. Returns per-material active counts and the
    number of candidates the span check dropped.
    """
    counts: dict[str, int] = {}
    dropped = 0
    materials = [
        m
        for m in store.list_materials(case_id)
        if m.kind == "case" and (material_ids is None or m.id in material_ids)
    ]
    with store.batch():
        stored = store.list_evidence(case_id)
        for material in materials:
            paragraphs = store.list_paragraphs(case_id, material.id, material.version)
            candidates, material_dropped = extract_candidates(
                case_id,
                material.id,
                material.version,
                material.provider,
                [(p.passage_id, p.text) for p in paragraphs],
            )
            dropped += material_dropped
            existing = {e.id: e for e in stored if e.material_id == material.id}
            produced: set[str] = set()
            changed = False
            for cand in candidates:
                produced.add(cand.id)
                previous = existing.get(cand.id)
                row = NewEvidence(
                    id=cand.id,
                    material_id=material.id,
                    material_version=material.version,
                    passage_id=cand.passage_id,
                    span=cand.span,
                    quote=cand.quote,
                    suggested_category=cand.suggested_category,
                    category_reason=cand.category_reason,
                    suggested_role=cand.suggested_role,
                    role_reason=cand.role_reason,
                    rules_version=RULES_VERSION,
                    category=previous.category if previous else None,
                    role=previous.role if previous else None,
                    dimension_choice=previous.dimension_choice if previous else None,
                    dimension_id=previous.dimension_id if previous else None,
                )
                if previous is None or as_new_evidence(previous) != row:
                    store.put_evidence(case_id, row)
                    changed = True
            for old in existing.values():
                if old.status == "active" and old.id not in produced:
                    store.put_evidence(case_id, as_new_evidence(old, status="superseded"))
                    changed = True
            counts[material.id] = len(candidates)
            if changed:
                store.append_audit(
                    case_id,
                    action="evidence.extract",
                    actor=actor,
                    object_type="material",
                    object_id=material.id,
                    item_count=len(candidates),
                )
    return counts, dropped


def refresh_after_import(store: CaseStore, case_id: str, material_id: str, *, actor: str) -> None:
    """Best-effort extraction after an import. A failure never undoes the material."""
    try:
        refresh_evidence(store, case_id, actor=actor, material_ids={material_id})
    except Exception as exc:
        # Only the exception type is logged: it must never quote material text.
        logger.error("evidence refresh after import failed: %s", type(exc).__name__)
