"""Case-level operations behind the routes: materials, evidence, claims, sections.

These sit in the interfaces layer because they combine store reads and writes
with the legacy-core bridge. Each public function runs inside one ``batch()``
where it writes more than one row, so a failure leaves nothing half written.
Audit rows carry names, ids and digests only.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import fields, replace
from datetime import UTC, datetime
from typing import Any, Final

from psychtool_next.adapters import legacy_core
from psychtool_next.adapters.store import (
    CaseStore,
    ClaimRecord,
    EvidenceRecord,
    MaterialRecord,
    NewEvidence,
    NewParagraph,
    NewSentence,
    SectionRecord,
)
from psychtool_next.application.egress_flow import EgressFlow
from psychtool_next.application.ingest_upload import ProcessedMaterial
from psychtool_next.domain.egress import EgressState
from psychtool_next.interfaces.server.context import ACTOR

logger = logging.getLogger("psychtool")

NO_CASCADE_TOAST: Final = (
    "Your change was saved. 0 sections were returned to Needs review. Unsaved text was not changed."
)


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def cascade_toast(claims: int, sections: int, egress: int) -> str:
    """Exact English toast for the correction cascade (ADR 0018)."""
    parts = ["Your change was saved."]
    if claims:
        parts.append(
            "1 citing statement is no longer marked verified."
            if claims == 1
            else f"{claims} citing statements are no longer marked verified."
        )
    parts.append(
        "1 section was returned to Needs review."
        if sections == 1
        else f"{sections} sections were returned to Needs review."
    )
    if egress:
        parts.append(
            "1 prepared request was invalidated and must be prepared again."
            if egress == 1
            else f"{egress} prepared requests were invalidated and must be prepared again."
        )
    parts.append("Unsaved text was not changed.")
    return " ".join(parts)


# --- materials -------------------------------------------------------------------


class StoreUploads:
    """``UploadStore`` over the case store. Originals are stored; masking is for egress."""

    def __init__(self, store: CaseStore) -> None:
        self._store = store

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
                actor=ACTOR,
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
            actor=ACTOR,
            object_type="material",
            object_id=material_id,
            content_hash=blocked_hash or None,
            item_count=blocked_count,
        )


def material_view(store: CaseStore, case_id: str, record: MaterialRecord) -> dict[str, Any]:
    paragraphs = store.list_paragraphs(case_id, record.id, record.version)
    return {
        "id": record.id,
        "case_id": case_id,
        "version": record.version,
        "title": record.title,
        "provider": record.provider,
        "date": record.date,
        "kind": record.kind,
        "passages": [{"id": p.passage_id, "text": p.text} for p in paragraphs],
    }


# --- evidence --------------------------------------------------------------------


def _as_new_evidence(record: EvidenceRecord, **changes: Any) -> NewEvidence:
    values = {f.name: getattr(record, f.name) for f in fields(NewEvidence)}
    values.update(changes)
    return NewEvidence(**values)


def refresh_evidence(
    store: CaseStore, case_id: str, material_ids: set[str] | None = None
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
            candidates, material_dropped = legacy_core.extract_candidates(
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
                    rules_version=legacy_core.RULES_VERSION,
                    category=previous.category if previous else None,
                    role=previous.role if previous else None,
                    dimension_choice=previous.dimension_choice if previous else None,
                    dimension_id=previous.dimension_id if previous else None,
                )
                if previous is None or _as_new_evidence(previous) != row:
                    store.put_evidence(case_id, row)
                    changed = True
            for old in existing.values():
                if old.status == "active" and old.id not in produced:
                    store.put_evidence(case_id, _as_new_evidence(old, status="superseded"))
                    changed = True
            counts[material.id] = len(candidates)
            if changed:
                store.append_audit(
                    case_id,
                    action="evidence.extract",
                    actor=ACTOR,
                    object_type="material",
                    object_id=material.id,
                    item_count=len(candidates),
                )
    return counts, dropped


def refresh_after_import(store: CaseStore, case_id: str, material_id: str) -> None:
    """Best-effort extraction after an import. A failure never undoes the material."""
    try:
        refresh_evidence(store, case_id, {material_id})
    except Exception as exc:
        # Only the exception type is logged: it must never quote material text.
        logger.error("evidence refresh after import failed: %s", type(exc).__name__)


def evidence_needs_extraction(store: CaseStore, case_id: str) -> bool:
    have = {(e.material_id, e.material_version) for e in store.list_evidence(case_id)}
    return any(
        m.kind == "case" and (m.id, m.version) not in have for m in store.list_materials(case_id)
    )


def evidence_items(store: CaseStore, case_id: str) -> list[dict[str, Any]]:
    category_labels, role_labels = legacy_core.evidence_labels()
    titles: dict[tuple[str, int], str] = {}
    positions: dict[tuple[str, int, str], int] = {}
    for material in store.list_materials(case_id):
        for version in store.list_material_versions(case_id, material.id):
            titles[(version.id, version.version)] = version.title
            for p in store.list_paragraphs(case_id, version.id, version.version):
                positions[(version.id, version.version, p.passage_id)] = p.index
    rows = [
        e
        for e in store.list_evidence(case_id)
        if e.status == "active" or e.category is not None or e.role is not None
    ]
    rows.sort(
        key=lambda e: (
            e.material_id,
            e.material_version,
            positions.get((e.material_id, e.material_version, e.passage_id), 0),
            e.span[0],
            e.id,
        )
    )
    return [
        {
            **evidence_choice_view(e),
            "quote": e.quote,
            "material_id": e.material_id,
            "material_title": titles.get((e.material_id, e.material_version), ""),
            "material_version": e.material_version,
            "passage_id": e.passage_id,
            "paragraph": positions.get((e.material_id, e.material_version, e.passage_id), 0),
            "start": e.span[0],
            "end": e.span[1],
            "category_label": category_labels.get(
                e.category or e.suggested_category, e.category or e.suggested_category
            ),
            "suggested_category_label": category_labels.get(
                e.suggested_category, e.suggested_category
            ),
            "role_label": role_labels.get(e.role or e.suggested_role, e.role or e.suggested_role),
            "dimension_id": None,
            "dimension_name": None,
            "dim_state": e.dim_state_suggested or "none",
            "dim_reason": e.dim_reason or "",
            "dim_set_by": "suggestion",
            "kept_because_corrected": e.status == "superseded",
        }
        for e in rows
    ]


def evidence_choice_view(e: EvidenceRecord) -> dict[str, Any]:
    """Effective category and role: the clinician's choice, else the suggestion."""
    category_by = "clinician" if e.category else "suggestion"
    role_by = "clinician" if e.role else "suggestion"
    return {
        "id": e.id,
        "category": e.category or e.suggested_category,
        "category_reason": (
            legacy_core.CLINICIAN_CATEGORY_REASON
            if category_by == "clinician"
            else e.category_reason
        ),
        "category_set_by": category_by,
        "suggested_category": e.suggested_category,
        "suggested_category_reason": e.category_reason,
        "role": e.role or e.suggested_role,
        "role_reason": (
            legacy_core.CLINICIAN_ROLE_REASON if role_by == "clinician" else e.role_reason
        ),
        "role_set_by": role_by,
        "suggested_role": e.suggested_role,
        "suggested_role_reason": e.role_reason,
    }


def set_evidence_choice(
    store: CaseStore,
    flow: EgressFlow,
    case_id: str,
    evidence_id: str,
    *,
    category: str | None,
    role: str | None,
    set_category: bool,
    set_role: bool,
) -> tuple[EvidenceRecord, dict[str, Any]]:
    """Record a category or role choice and run the correction cascade (ADR 0018).

    The cascade runs only when the effective category actually changes. Citing
    verified claims return to pending, approved sections citing any claim built on
    the evidence return to needs review, and unsent requests that reference it are
    invalidated, all in the same transaction as the choice. Raises ``KeyError``
    for an unknown evidence id.
    """
    current = store.get_evidence(case_id, evidence_id)
    if current is None:
        raise KeyError(evidence_id)
    before = current.category or current.suggested_category
    after = (
        (category if category is not None else current.suggested_category)
        if set_category
        else before
    )
    cascade = set_category and after != before
    with store.batch():
        updated = current
        if set_category and current.category != category:
            updated = replace(updated, category=category)
            store.put_evidence(case_id, _as_new_evidence(updated))
            store.append_audit(
                case_id,
                action="evidence.categorize",
                actor=ACTOR,
                object_type="evidence",
                object_id=evidence_id,
                value=category if category is not None else "reset",
            )
        if set_role and current.role != role:
            updated = replace(updated, role=role)
            store.put_evidence(case_id, _as_new_evidence(updated))
            store.append_audit(
                case_id,
                action="evidence.set_role",
                actor=ACTOR,
                object_type="evidence",
                object_id=evidence_id,
                value=role if role is not None else "reset",
            )
        invalidation = (
            _cascade(store, flow, case_id, evidence_id)
            if cascade
            else {"claims": [], "sections": [], "egress": [], "toast": NO_CASCADE_TOAST}
        )
    return updated, invalidation


def _cascade(store: CaseStore, flow: EgressFlow, case_id: str, evidence_id: str) -> dict[str, Any]:
    citing = [c for c in store.list_claims(case_id) if evidence_id in c.evidence_ids]
    citing_ids = {c.id for c in citing}
    flipped = sorted(c.id for c in citing if c.status in {"verified", "conflict-viewed"})
    for claim_id in flipped:
        store.set_claim_status(case_id, claim_id, "pending")
    sections = sorted(
        s.key for s in store.list_sections(case_id) if s.approval and citing_ids & set(s.claim_ids)
    )
    for key in sections:
        current = store.get_section(case_id, key)
        if current is not None:
            _return_to_review(store, case_id, current)
    unsent: list[str] = []
    for staged in store.list_staged(case_id):
        if staged.state not in {EgressState.PREPARED, EgressState.APPROVED}:
            continue
        history = store.get_staged_history(case_id, staged.id)
        cited = dict(history.source_evidence_ids) if history else {}
        names = {name for name, _version in staged.source_versions}
        if any(evidence_id in ids for ids in cited.values()) or names & citing_ids:
            unsent.append(staged.id)
    invalidated = sorted(flow.invalidate_unsent(case_id, unsent, "evidence_changed"))
    return {
        "claims": flipped,
        "sections": sections,
        "egress": invalidated,
        "toast": cascade_toast(len(flipped), len(sections), len(invalidated)),
    }


def _return_to_review(store: CaseStore, case_id: str, current: SectionRecord) -> None:
    """New section version with the same text, claims and sentences; approval removed."""
    version = current.version + 1
    sentences = store.list_sentences(case_id, current.id)
    store.put_section(
        case_id,
        id=current.id,
        key=current.key,
        text=current.text,
        saved=True,
        approval=False,
        updated_at=utc_now(),
        version=version,
        template_version=current.template_version,
        review_gate=current.review_gate,
        reviewer=current.reviewer,
        claim_ids=current.claim_ids,
    )
    store.replace_sentences(
        case_id,
        current.id,
        [
            NewSentence(
                id=s.id, ordinal=s.ordinal, text=s.text, state=s.state, evidence_ids=s.evidence_ids
            )
            for s in sentences
        ],
        section_version=version,
    )
    store.append_audit(
        case_id,
        action="section.needs_review",
        actor=ACTOR,
        object_type="section",
        object_id=current.id,
    )


# --- claims ----------------------------------------------------------------------


def claim_view(claim: ClaimRecord) -> dict[str, Any]:
    return {
        "id": claim.id,
        "case_id": claim.case_id,
        "version": claim.version,
        "source_document_id": claim.material_id,
        "source_version": claim.material_version,
        "source_passage_id": claim.passage_id or "",
        "provider_role": claim.provider_role,
        "observation_setting": claim.observation_setting,
        "record_time": claim.record_time,
        "event_time": claim.event_time,
        "category": claim.category,
        "topic": claim.topic,
        "text": claim.text,
        "verification_status": claim.status,
        "evidence_ids": list(claim.evidence_ids),
    }


def suggest_claims(
    store: CaseStore, case_id: str, material_id: str, provider_role: str
) -> list[dict[str, Any]]:
    """One suggestion per passage that has stored active evidence. ``ValueError`` if refused."""
    if provider_role not in {"self_report", "other_report", "clinician_interpretation"}:
        raise ValueError("unknown provider role")
    material = store.get_material(case_id, material_id)
    if material is None:
        raise ValueError("unknown material")
    by_passage: dict[str, list[str]] = {}
    for e in store.list_evidence(case_id):
        if (
            e.material_id == material.id
            and e.material_version == material.version
            and e.status == "active"
        ):
            by_passage.setdefault(e.passage_id, []).append(e.id)
    return [
        {
            "id": f"{material.id}-v{material.version}-{p.passage_id}",
            "source_document_id": material.id,
            "source_version": material.version,
            "source_passage_id": p.passage_id,
            "source_text": p.text,
            "text": p.text,
            "provider_role": provider_role,
            "observation_setting": "intake",
            "record_time": material.date,
            "event_time": None,
            "category": "source_statement",
            "topic": "general",
            "evidence_ids": sorted(by_passage[p.passage_id]),
        }
        for p in store.list_paragraphs(case_id, material.id, material.version)
        if p.passage_id in by_passage
    ]


def accept_claim(store: CaseStore, case_id: str, suggestion: dict[str, Any]) -> ClaimRecord:
    """Store an accepted suggestion as a pending claim. ``ValueError`` for any mismatch."""
    material = store.get_material(case_id, str(suggestion["source_document_id"]))
    if material is None or material.version != suggestion["source_version"]:
        raise ValueError("source changed")
    paragraph = next(
        (
            p
            for p in store.list_paragraphs(case_id, material.id, material.version)
            if p.passage_id == suggestion["source_passage_id"]
        ),
        None,
    )
    if paragraph is None or paragraph.text != suggestion["source_text"]:
        raise ValueError("source changed")
    if suggestion["id"] != f"{material.id}-v{material.version}-{paragraph.passage_id}":
        raise ValueError("id mismatch")
    if suggestion["record_time"] != material.date:
        raise ValueError("record time mismatch")
    evidence_ids = list(suggestion["evidence_ids"])
    known = {
        e.id
        for e in store.list_evidence(case_id)
        if e.material_id == material.id and e.material_version == material.version
    }
    if not evidence_ids or any(i not in known for i in evidence_ids):
        raise ValueError("invalid evidence ids")
    if store.get_claim(case_id, suggestion["id"]) is not None:
        raise ValueError("claim already exists")
    with store.batch():
        claim = store.add_claim(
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
            actor=ACTOR,
            object_type="claim",
            object_id=claim.id,
        )
    return claim


# --- sections --------------------------------------------------------------------


def section_status(record: SectionRecord) -> str:
    """Legacy-compatible label from the stored flags.

    ``approval`` is approved. A saved, unapproved section that still carries a
    reviewer was returned for review by the correction cascade.
    """
    if record.approval:
        return "approved"
    if record.saved and record.reviewer:
        return "needs_review"
    return "draft"


def sentence_views(store: CaseStore, case_id: str, section_id: str) -> list[dict[str, Any]]:
    return [
        {
            "sentence_id": s.id,
            "ordinal": s.ordinal,
            "text": s.text,
            "evidence_ids": list(s.evidence_ids),
            "state": s.state,
        }
        for s in store.list_sentences(case_id, section_id)
    ]


def section_view(
    store: CaseStore, case_id: str, template_id: str, record: SectionRecord
) -> dict[str, Any]:
    return {
        "section_id": record.key,
        "template_id": template_id,
        "template_version": record.template_version,
        "case_id": case_id,
        "version": record.version,
        "text": record.text,
        "claim_ids": list(record.claim_ids),
        "status": section_status(record),
        "review_gate": record.review_gate,
        "reviewer": record.reviewer,
        "updated_at": record.updated_at,
        "sentences": sentence_views(store, case_id, record.id),
    }


def cite_inputs(store: CaseStore, case_id: str, section_key: str) -> dict[str, Any]:
    """Evidence, known ids, existing sentences and uploaded texts for the citation check."""
    evidence = store.list_evidence(case_id)
    existing = store.get_section(case_id, section_key)
    uploaded = [
        p.text
        for m in store.list_materials(case_id)
        for p in store.list_paragraphs(case_id, m.id, m.version)
    ]
    return {
        "evidence": {e.id: e.quote for e in evidence if e.status == "active"},
        "known_evidence_ids": [e.id for e in evidence],
        "existing": (
            [
                legacy_core.CiteSentence(s.id, s.ordinal, s.text, s.evidence_ids, s.state)
                for s in store.list_sentences(case_id, existing.id)
            ]
            if existing is not None
            else []
        ),
        "uploaded_texts": uploaded,
    }


def canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
