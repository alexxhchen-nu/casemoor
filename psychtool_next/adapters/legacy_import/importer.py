"""``LegacyImporter``: copy a Legacy_System workspace into the new case store (R5.6, R5.9, R5.10).

Flow: read the whole legacy source, build the full plan in memory, check that
no legacy field is left without a place, write the plan into a scratch in-memory
store to get the exact expected result, and only then write the target in one
``CaseStore.batch()`` transaction. A failure at any step leaves the target as it
was, and the target file is not opened before the plan is complete.

Mapping rules:

- case: ``id``, ``created_at`` and the first-upload confirmation time kept;
  ``name`` is the case id. Known names go to ``known_names``.
- material: every version is stored with title, provider, date, kind and every
  paragraph (id, position, text). ``text_hash`` is the SHA-256 of that
  version's paragraph texts joined by a blank line, in position order.
- evidence, dimensions: every row, with the clinician's choices and the
  category, role and dimension suggestions.
- claim: every version with attribution, category, topic, times, the cited
  material version and passage, and its evidence links. The span is the cited
  passage's character range inside that material version's joined text.
  ``status`` is the legacy verification status unchanged.
- section: id ``<template_id>.<section_id>``; key is ``section_id`` unless two
  templates of one case share it, then the id. Every version is stored with its
  template version, review gate, reviewer, cited claims and sentences (with
  their evidence links). ``approval`` is ``status == approved``; ``saved`` is
  true for every non-empty status. ``draft`` and ``needs_review`` both become
  saved without approval; the report counts them under ``merged_states``.
- staged request: ``content`` is the canonical JSON of the outbound envelope,
  ``content_hash`` is recomputed over it with the new rule. A request in state
  ``approved`` is imported as ``prepared`` so a person approves it again
  (R5.9); ``downgraded_to_prepared`` counts them. Everything else the legacy
  request carried (purpose, tier, identifier categories, approval fields and
  times, evidence ids of its source references, the legacy status name) goes to
  ``staged_request_history``, which never decides whether a request is sent.
- audit: action, order, timestamp and the object, hash, target, count and value
  fields kept. The hash chain is rebuilt with actor ``legacy_import``; legacy
  chain hashes are not kept because a hash is computed from the other fields
  and the new chain covers them.

Not copied, counted in ``ImportReport.unmapped``:

- ``material_token_maps``. Each row maps a redaction token back to the original
  identifier text. The new store must not hold a reversible copy of masked
  identifiers, and no new code reads one, so the rows are neither read nor
  written; only their number is reported.
- audit rows tied to no imported case. Every table is keyed by case, so such a
  row has no home. They are counted as read and as unmapped.

Any other legacy field that carries a value but has no place (a send lock owner
on a request, a non-empty ``drafts`` or ``reviews`` directory, a key of a JSON
file the schema does not know, a reference to a claim or evidence row that does
not exist) aborts the import before anything is written and the error names the
field (R5.10). Names come from ``UNPLACED_FIELDS`` only, never from file content.
"""

from __future__ import annotations

import hashlib
import sqlite3
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from psychtool_next.adapters.legacy_import.readers import read_json_workspace, read_sqlite
from psychtool_next.adapters.legacy_import.report import (
    ENTITIES,
    UNPLACED_FIELDS,
    ImportReport,
    LegacyImportError,
    SourceError,
    UnmappedItem,
)
from psychtool_next.adapters.legacy_import.source import (
    SrcBundle,
    SrcCase,
    SrcClaim,
    SrcMaterial,
    SrcSection,
    SrcStaged,
)
from psychtool_next.adapters.store import (
    AuditRecord,
    CaseRecord,
    CaseStore,
    ClaimRecord,
    DimensionRecord,
    EvidenceRecord,
    MaterialRecord,
    NewDimension,
    NewEvidence,
    NewParagraph,
    NewSentence,
    ParagraphRecord,
    SectionRecord,
    SentenceRecord,
    StagedHistoryRecord,
    StagedRequestRecord,
    StoreError,
)
from psychtool_next.domain.egress import EgressState, content_hash

AUDIT_ACTOR = "legacy_import"

_STATE_BY_STATUS: Mapping[str, EgressState] = {
    "prepared": EgressState.PREPARED,
    "approved": EgressState.PREPARED,  # a person approves again (R5.9)
    "sent": EgressState.SENT,
    "invalidated": EgressState.DRAFTED,
    "send_interrupted": EgressState.UNCERTAIN,
}

NOTES: Mapping[str, str] = {
    "material_token_maps": "reversible redaction maps are never copied; counted only",
    "audit_entries.unattached": "legacy audit rows without an imported case have no home",
}


class _ConflictError(Exception):
    """A case with this id exists in the target with different content."""


class _VerifyError(Exception):
    """Read-back after writing did not match the plan."""


class _Clock:
    """Clock handed to ``CaseStore``; the importer sets the time before each write."""

    def __init__(self) -> None:
        self.now = datetime.min

    def __call__(self) -> datetime:
        return self.now


@dataclass(frozen=True)
class _Material:
    record: MaterialRecord
    paragraphs: tuple[NewParagraph, ...]


@dataclass(frozen=True)
class _Section:
    record: SectionRecord
    sentences: tuple[NewSentence, ...]


@dataclass(frozen=True)
class _Staged:
    request: StagedRequestRecord
    history: StagedHistoryRecord


@dataclass(frozen=True)
class _AuditRow:
    at: datetime
    action: str
    object_type: str | None
    object_id: str | None
    content_hash: str | None
    destination: str | None
    item_count: int | None
    value: str | None


@dataclass(frozen=True)
class _Plan:
    case: CaseRecord
    known_names: tuple[str, ...]
    materials: tuple[_Material, ...]
    evidence: tuple[NewEvidence, ...]
    dimensions: tuple[NewDimension, ...]
    claims: tuple[ClaimRecord, ...]
    sections: tuple[_Section, ...]
    staged: tuple[_Staged, ...]
    audit: tuple[_AuditRow, ...]
    downgraded: int
    merged: Mapping[str, int]


@dataclass(frozen=True)
class _Snapshot:
    """Everything the store holds for one case, in a form that compares by value."""

    case: CaseRecord
    known_names: tuple[str, ...]
    materials: tuple[MaterialRecord, ...]
    paragraphs: tuple[ParagraphRecord, ...]
    evidence: tuple[EvidenceRecord, ...]
    dimensions: tuple[DimensionRecord, ...]
    claims: tuple[ClaimRecord, ...]
    sections: tuple[SectionRecord, ...]
    sentences: tuple[SentenceRecord, ...]
    staged: tuple[StagedRequestRecord, ...]
    history: tuple[StagedHistoryRecord, ...]
    audit: tuple[AuditRecord, ...]  # ``id`` zeroed: row ids are global to the file


def _parse_time(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise SourceError("source_invalid") from None


def _joined(material: SrcMaterial) -> str:
    return "\n\n".join(text for _, text in material.passages)


def _span(material: SrcMaterial, passage_id: str) -> tuple[int, int]:
    offset = 0
    for pid, text in material.passages:
        if pid == passage_id:
            return offset, offset + len(text)
        offset += len(text) + 2
    raise SourceError("source_invalid")


def _no_place(field: str) -> SourceError:
    return SourceError("field_without_place", field)


def _plan_materials(case: SrcCase) -> tuple[_Material, ...]:
    newest: dict[str, int] = {}
    for m in case.materials:
        newest[m.id] = max(newest.get(m.id, 0), m.version)
    out: list[_Material] = []
    for m in sorted(case.materials, key=lambda row: (row.id, row.version)):
        record = MaterialRecord(
            id=m.id,
            case_id=case.case_id,
            version=m.version,
            kind=m.kind,
            text_hash=hashlib.sha256(_joined(m).encode("utf-8")).hexdigest(),
            title=m.title,
            provider=m.provider,
            date=m.date,
            is_current=m.version == newest[m.id],
        )
        paragraphs = tuple(NewParagraph(text=text, passage_id=pid) for pid, text in m.passages)
        out.append(_Material(record, paragraphs))
    return tuple(out)


def _plan_claims(
    case: SrcCase, by_version: Mapping[tuple[str, int], SrcMaterial], evidence_ids: frozenset[str]
) -> tuple[ClaimRecord, ...]:
    newest: dict[str, int] = {}
    for c in case.claims:
        newest[c.id] = max(newest.get(c.id, 0), c.version)
    return tuple(
        _claim_record(case.case_id, c, by_version, evidence_ids, c.version == newest[c.id])
        for c in sorted(case.claims, key=lambda row: (row.id, row.version))
    )


def _claim_record(
    cid: str,
    claim: SrcClaim,
    by_version: Mapping[tuple[str, int], SrcMaterial],
    evidence_ids: frozenset[str],
    is_current: bool,
) -> ClaimRecord:
    source = by_version.get((claim.source_document_id, claim.source_version))
    if source is None:
        raise SourceError("source_invalid")
    if not set(claim.evidence_ids) <= evidence_ids:
        raise _no_place("claim_evidence_links")
    return ClaimRecord(
        id=claim.id,
        case_id=cid,
        material_id=claim.source_document_id,
        material_version=claim.source_version,
        passage_id=claim.source_passage_id,
        span=_span(source, claim.source_passage_id),
        text=claim.text,
        status=claim.status,
        version=claim.version,
        provider_role=claim.provider_role,
        observation_setting=claim.observation_setting,
        record_time=claim.record_time,
        event_time=claim.event_time,
        category=claim.category,
        topic=claim.topic,
        is_current=is_current,
        evidence_ids=tuple(sorted(set(claim.evidence_ids))),
    )


def _plan_sections(
    case: SrcCase, claim_ids: frozenset[str], evidence_ids: frozenset[str], merged: Counter[str]
) -> tuple[_Section, ...]:
    newest: dict[tuple[str, str], int] = {}
    for s in case.sections:
        key = (s.template_id, s.section_id)
        newest[key] = max(newest.get(key, 0), s.version)
    latest = [s for s in case.sections if s.version == newest[(s.template_id, s.section_id)]]
    key_use = Counter(s.section_id for s in latest)
    out: list[_Section] = []
    for s in sorted(case.sections, key=lambda row: (row.template_id, row.section_id, row.version)):
        is_current = s.version == newest[(s.template_id, s.section_id)]
        out.append(
            _section(
                case.case_id, s, key_use[s.section_id] > 1, is_current, claim_ids, evidence_ids
            )
        )
        if s.status in ("draft", "needs_review"):
            merged["sections.status_detail"] += 1
    return tuple(out)


def _section(
    cid: str,
    section: SrcSection,
    shared_key: bool,
    is_current: bool,
    claim_ids: frozenset[str],
    evidence_ids: frozenset[str],
) -> _Section:
    if not set(section.claim_ids) <= claim_ids:
        raise _no_place("sections.claim_ids")
    row_id = f"{section.template_id}.{section.section_id}"
    sentences: list[NewSentence] = []
    for sentence in section.sentences:
        if not set(sentence.evidence_ids) <= evidence_ids:
            raise _no_place("sentence_evidence_links")
        sentences.append(
            NewSentence(
                id=sentence.id,
                ordinal=sentence.ordinal,
                text=sentence.text,
                state=sentence.state,
                evidence_ids=tuple(sorted(set(sentence.evidence_ids))),
            )
        )
    record = SectionRecord(
        id=row_id,
        case_id=cid,
        key=row_id if shared_key else section.section_id,
        text=section.text,
        saved=section.status != "empty",
        approval=section.status == "approved",
        updated_at=_parse_time(section.updated_at).isoformat(),
        version=section.version,
        template_version=section.template_version,
        review_gate=section.review_gate,
        reviewer=section.reviewer,
        is_current=is_current,
        claim_ids=tuple(dict.fromkeys(section.claim_ids)),
    )
    return _Section(record, tuple(sentences))


def _staged(cid: str, r: SrcStaged) -> _Staged:
    state = _STATE_BY_STATUS.get(r.status)
    if state is None:
        raise SourceError("source_invalid")
    request = StagedRequestRecord(
        id=r.request_id,
        case_id=cid,
        content=r.envelope,
        content_hash=content_hash(r.envelope),
        destination=r.destination,
        source_versions=tuple((f"{kind}:{ref_id}", version) for kind, ref_id, version, _ in r.refs),
        state=state,
    )
    history = StagedHistoryRecord(
        case_id=cid,
        request_id=r.request_id,
        source_status=r.status,
        purpose=r.purpose,
        data_tier=r.data_tier,
        identifier_categories=r.identifier_categories,
        approval_mode=r.approval_mode,
        reviewer=r.reviewer,
        approval_reason=r.approval_reason,
        prepared_at=r.prepared_at,
        approved_at=r.approved_at,
        sent_at=r.sent_at,
        source_evidence_ids=tuple((f"{kind}:{ref_id}", ids) for kind, ref_id, _, ids in r.refs),
    )
    return _Staged(request, history)


def _plan_case(case: SrcCase) -> _Plan:
    cid = case.case_id
    materials = _plan_materials(case)
    by_version = {(m.id, m.version): m for m in case.materials}
    for e in case.evidence:
        source = by_version.get((e.material_id, e.material_version))
        if source is None or e.passage_id not in {pid for pid, _ in source.passages}:
            raise SourceError("source_invalid")
    for d in case.dimensions:
        source = by_version.get((d.list_material_id, d.list_version))
        if source is None or d.passage_id not in {pid for pid, _ in source.passages}:
            raise SourceError("source_invalid")
    evidence_ids = frozenset(e.id for e in case.evidence)
    claims = _plan_claims(case, by_version, evidence_ids)
    merged: Counter[str] = Counter()
    sections = _plan_sections(case, frozenset(c.id for c in case.claims), evidence_ids, merged)
    staged = tuple(_staged(cid, r) for r in case.staged)
    audit = tuple(
        _AuditRow(
            at=_parse_time(a.ts),
            action=a.action,
            object_type=a.object_type,
            object_id=a.object_id,
            content_hash=a.content_hash,
            destination=a.destination,
            item_count=a.item_count,
            value=a.value,
        )
        for a in case.audit
    )
    confirmed = case.synthetic_confirmed_at
    return _Plan(
        case=CaseRecord(
            id=cid,
            name=cid,
            created_at=_parse_time(case.created_at).isoformat(),
            synthetic_confirmed_at=None
            if confirmed is None
            else _parse_time(confirmed).isoformat(),
        ),
        known_names=tuple(sorted(set(case.known_names))),
        materials=materials,
        evidence=tuple(
            NewEvidence(
                id=e.id,
                material_id=e.material_id,
                material_version=e.material_version,
                passage_id=e.passage_id,
                span=(e.start, e.end),
                quote=e.quote,
                suggested_category=e.suggested_category,
                category_reason=e.category_reason,
                suggested_role=e.suggested_role,
                role_reason=e.role_reason,
                rules_version=e.rules_version,
                category=e.category,
                role=e.role,
                suggested_dimension_id=e.suggested_dimension_id,
                dim_state_suggested=e.dim_state_suggested,
                dim_reason=e.dim_reason,
                dimension_choice=e.dimension_choice,
                dimension_id=e.dimension_id,
                status=e.status,
                dim_rules_version=e.dim_rules_version,
            )
            for e in case.evidence
        ),
        dimensions=tuple(
            NewDimension(
                id=d.id,
                list_material_id=d.list_material_id,
                list_version=d.list_version,
                passage_id=d.passage_id,
                span=(d.start, d.end),
                name=d.name,
            )
            for d in case.dimensions
        ),
        claims=claims,
        sections=sections,
        staged=staged,
        audit=audit,
        downgraded=sum(1 for r in case.staged if r.status == "approved"),
        merged=dict(merged),
    )


# --- writing and reading back ---------------------------------------------------


def _write_case(store: CaseStore, clock: _Clock, plan: _Plan) -> None:
    case = plan.case
    cid = case.id
    clock.now = datetime.fromisoformat(case.created_at)
    store.create_case(cid, case.name, synthetic_confirmed_at=case.synthetic_confirmed_at)
    if plan.known_names:
        store.set_known_names(cid, plan.known_names)
    for m in plan.materials:
        r = m.record
        store.add_material(
            cid,
            id=r.id,
            version=r.version,
            kind=r.kind,
            text_hash=r.text_hash,
            title=r.title,
            provider=r.provider,
            date=r.date,
            paragraphs=m.paragraphs,
        )
    for evidence in plan.evidence:
        store.put_evidence(cid, evidence)
    for dimension in plan.dimensions:
        store.put_dimension(cid, dimension)
    for c in plan.claims:
        store.add_claim(
            cid,
            id=c.id,
            version=c.version,
            material_id=c.material_id,
            material_version=c.material_version,
            passage_id=c.passage_id,
            span=c.span,
            text=c.text,
            status=c.status,
            provider_role=c.provider_role,
            observation_setting=c.observation_setting,
            record_time=c.record_time,
            event_time=c.event_time,
            category=c.category,
            topic=c.topic,
            evidence_ids=c.evidence_ids,
        )
    for s in plan.sections:
        sec = s.record
        store.put_section(
            cid,
            id=sec.id,
            key=sec.key,
            text=sec.text,
            saved=sec.saved,
            approval=sec.approval,
            updated_at=sec.updated_at,
            version=sec.version,
            template_version=sec.template_version,
            review_gate=sec.review_gate,
            reviewer=sec.reviewer,
            claim_ids=sec.claim_ids,
        )
        if s.sentences:
            store.replace_sentences(cid, sec.id, s.sentences, section_version=sec.version)
    for staged in plan.staged:
        q = staged.request
        store.save_staged(
            cid,
            id=q.id,
            content=q.content,
            content_hash=q.content_hash,
            destination=q.destination,
            source_versions=q.source_versions,
            state=q.state,
        )
        store.put_staged_history(cid, staged.history)
    for row in plan.audit:
        clock.now = row.at
        store.append_audit(
            cid,
            action=row.action,
            actor=AUDIT_ACTOR,
            object_type=row.object_type,
            object_id=row.object_id,
            content_hash=row.content_hash,
            destination=row.destination,
            item_count=row.item_count,
            value=row.value,
        )


def _snapshot(store: CaseStore, case_id: str) -> _Snapshot | None:
    case = store.get_case(case_id)
    if case is None:
        return None
    materials: list[MaterialRecord] = []
    paragraphs: list[ParagraphRecord] = []
    for current in store.list_materials(case_id):
        for m in store.list_material_versions(case_id, current.id):
            materials.append(m)
            paragraphs += store.list_paragraphs(case_id, m.id, m.version)
    claims = [
        c for cur in store.list_claims(case_id) for c in store.list_claim_versions(case_id, cur.id)
    ]
    sections: list[SectionRecord] = []
    sentences: list[SentenceRecord] = []
    for current_section in store.list_sections(case_id):
        for s in store.list_section_versions(case_id, current_section.id):
            sections.append(s)
            sentences += store.list_sentences(case_id, s.id, section_version=s.version)
    staged = store.list_staged(case_id)
    history = [h for q in staged if (h := store.get_staged_history(case_id, q.id)) is not None]
    return _Snapshot(
        case=case,
        known_names=tuple(store.list_known_names(case_id)),
        materials=tuple(materials),
        paragraphs=tuple(paragraphs),
        evidence=tuple(store.list_evidence(case_id)),
        dimensions=tuple(store.list_dimensions(case_id)),
        claims=tuple(claims),
        sections=tuple(sections),
        sentences=tuple(sentences),
        staged=tuple(staged),
        history=tuple(history),
        audit=tuple(replace(a, id=0) for a in store.list_audit(case_id)),
    )


def _expected(plan: _Plan) -> _Snapshot:
    """What the store returns for this plan, found by writing it to a scratch store."""
    clock = _Clock()
    with CaseStore(":memory:", clock=clock) as scratch:
        _write_case(scratch, clock, plan)
        snapshot = _snapshot(scratch, plan.case.id)
    if snapshot is None:  # pragma: no cover - the case was just created
        raise _VerifyError
    return snapshot


def _counts(snapshot: _Snapshot) -> Counter[str]:
    return Counter(
        {
            "cases": 1,
            "known_names": len(snapshot.known_names),
            "materials": len(snapshot.materials),
            "paragraphs": len(snapshot.paragraphs),
            "evidence": len(snapshot.evidence),
            "dimensions": len(snapshot.dimensions),
            "claims": len(snapshot.claims),
            "claim_evidence_links": sum(len(c.evidence_ids) for c in snapshot.claims),
            "sections": len(snapshot.sections),
            "section_claim_links": sum(len(s.claim_ids) for s in snapshot.sections),
            "sentences": len(snapshot.sentences),
            "sentence_evidence_links": sum(len(s.evidence_ids) for s in snapshot.sentences),
            "staged_requests": len(snapshot.staged),
            "audit_entries": len(snapshot.audit),
        }
    )


def _read_counts(bundle: SrcBundle) -> dict[str, int]:
    counts: Counter[str] = Counter(dict.fromkeys(ENTITIES, 0))
    counts["audit_entries"] += bundle.unattached_audit_rows
    for c in bundle.cases:
        counts["cases"] += 1
        counts["known_names"] += len(set(c.known_names))
        counts["materials"] += len(c.materials)
        counts["paragraphs"] += sum(len(m.passages) for m in c.materials)
        counts["evidence"] += len(c.evidence)
        counts["dimensions"] += len(c.dimensions)
        counts["claims"] += len(c.claims)
        counts["claim_evidence_links"] += sum(len(set(x.evidence_ids)) for x in c.claims)
        counts["sections"] += len(c.sections)
        counts["section_claim_links"] += sum(len(set(s.claim_ids)) for s in c.sections)
        counts["sentences"] += sum(len(s.sentences) for s in c.sections)
        counts["sentence_evidence_links"] += sum(
            len(set(t.evidence_ids)) for s in c.sections for t in s.sentences
        )
        counts["staged_requests"] += len(c.staged)
        counts["audit_entries"] += len(c.audit)
    return dict(counts)


def _first_unplaced(bundle: SrcBundle) -> str | None:
    """The first field name (in sorted order) that has a value and no place, if any."""
    names: set[str] = set()
    for case in bundle.cases:
        names.update(case.unmapped)
        for group in (case.materials, case.evidence, case.claims, case.sections):
            for row in group:
                names.update(row.unmapped)
        for staged in case.staged:
            names.update(staged.unmapped)
        for entry in case.audit:
            names.update(entry.unmapped)
    return min(names) if names else None


def _unmapped_items(bundle: SrcBundle) -> tuple[UnmappedItem, ...]:
    counter: Counter[str] = Counter()
    counter["audit_entries.unattached"] += bundle.unattached_audit_rows
    for case in bundle.cases:
        counter.update(dict(case.not_copied))
    return tuple(
        UnmappedItem(field=name, count=count, note=NOTES[name])
        for name, count in sorted(counter.items())
        if count > 0
    )


class LegacyImporter:
    """Import legacy workspaces into the SQLite case store at ``target``."""

    def __init__(self, target: str | Path) -> None:
        self._target = Path(target)

    def import_sqlite(self, source: str | Path) -> ImportReport:
        """Import every case of a legacy SQLite file (opened read-only)."""
        return self._run(lambda: read_sqlite(source))

    def import_json_workspace(self, workspace: str | Path) -> ImportReport:
        """Import one legacy JSON workspace directory (read with plain file reads)."""
        return self._run(lambda: read_json_workspace(workspace))

    def _run(self, load: Callable[[], SrcBundle]) -> ImportReport:
        kind = "unknown"
        read: dict[str, int] = dict.fromkeys(ENTITIES, 0)
        try:
            bundle = load()
            kind = bundle.kind
            read = _read_counts(bundle)
            unplaced = _first_unplaced(bundle)
            if unplaced is not None:
                raise SourceError("field_without_place", unplaced)
            plans = [_plan_case(case) for case in bundle.cases]
            expected = [_expected(plan) for plan in plans]
            written, present, downgraded, merged = self._write(plans, expected)
        except LegacyImportError:
            raise
        except SourceError as error:
            raise self._abort(error.reason, kind, read, error.field) from None
        except _ConflictError:
            raise self._abort("conflict_existing_case", kind, read) from None
        except _VerifyError:
            raise self._abort("verification_failed", kind, read) from None
        except StoreError:
            raise self._abort("store_rejected", kind, read) from None
        except (sqlite3.Error, OSError):
            raise self._abort("store_failed", kind, read) from None
        except Exception:
            raise self._abort("unexpected_error", kind, read) from None
        return ImportReport(
            source_kind=kind,
            read=read,
            written=written,
            unmapped=_unmapped_items(bundle),
            already_present=tuple(present),
            downgraded_to_prepared=downgraded,
            merged_states=merged,
        )

    def _abort(
        self, reason: str, kind: str, read: Mapping[str, int], field: str | None = None
    ) -> LegacyImportError:
        # A field name is shown only when it is one of the closed schema names.
        shown = field if field in UNPLACED_FIELDS else None
        report = ImportReport(
            source_kind=kind,
            read=dict(read),
            written=dict.fromkeys(ENTITIES, 0),
            aborted_reason=reason,
            aborted_field=shown,
        )
        return LegacyImportError(reason, report, shown)

    def _write(
        self, plans: list[_Plan], expected: list[_Snapshot]
    ) -> tuple[dict[str, int], list[str], int, dict[str, int]]:
        written: Counter[str] = Counter(dict.fromkeys(ENTITIES, 0))
        merged: Counter[str] = Counter()
        present: list[str] = []
        downgraded = 0
        clock = _Clock()
        store = CaseStore(self._target, clock=clock)
        try:
            with store.batch():
                for plan, want in zip(plans, expected, strict=True):
                    existing = _snapshot(store, plan.case.id)
                    if existing is not None:
                        if existing != want:
                            raise _ConflictError
                        present.append(plan.case.id)
                        continue
                    _write_case(store, clock, plan)
                    stored = _snapshot(store, plan.case.id)
                    if stored != want or stored is None:
                        raise _VerifyError
                    written.update(_counts(stored))
                    downgraded += plan.downgraded
                    merged.update(plan.merged)
        finally:
            store.close()
        return dict(written), present, downgraded, dict(merged)
