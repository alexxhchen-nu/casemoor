"""``LegacyImporter``: copy a Legacy_System workspace into the new case store (R5.6).

Flow: read the whole legacy source and build the full plan in memory, then
write everything in one ``CaseStore.batch()`` transaction. A failure at any
step leaves the target as it was. Nothing is opened for writing before the
source has been read and planned.

Mapping rules (see ``NOTES`` for what is reported as unmapped):

- case: ``id`` and ``created_at`` kept, ``name`` is the case id.
- material: only the latest version of each id is stored. ``text_hash`` is the
  SHA-256 of the passage texts joined by a blank line, in position order.
- claim: only the latest version of each id. The span is the cited passage's
  character range inside its material's joined text. ``status`` is the legacy
  verification status unchanged.
- section: id ``<template_id>.<section_id>``; key is ``section_id`` unless two
  templates of one case share it, then the id. ``approval`` is
  ``status == approved``; ``saved`` is true for every non-empty status. Only
  the latest version of each section is stored.
- staged request: ``content`` is the canonical JSON of the outbound envelope,
  ``content_hash`` is recomputed over it with the new rule.
- audit: action, order and timestamp kept; the new chain is rebuilt.
"""

from __future__ import annotations

import hashlib
import sqlite3
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from psychtool_next.adapters.legacy_import.readers import read_json_workspace, read_sqlite
from psychtool_next.adapters.legacy_import.report import (
    ENTITIES,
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
)
from psychtool_next.adapters.store import (
    AuditRecord,
    CaseRecord,
    CaseStore,
    ClaimRecord,
    MaterialRecord,
    SectionRecord,
    StagedRequestRecord,
    StoreError,
)
from psychtool_next.domain.egress import EgressState, content_hash

AUDIT_ACTOR = "legacy_import"

_STATE_BY_STATUS: Mapping[str, EgressState] = {
    "prepared": EgressState.PREPARED,
    "approved": EgressState.APPROVED,
    "sent": EgressState.SENT,
    "invalidated": EgressState.DRAFTED,
    "send_interrupted": EgressState.UNCERTAIN,
}

NOTES: Mapping[str, str] = {
    "cases.synthetic_confirmed_at": "no field for the first-upload confirmation time",
    "cases.known_names": "no table for known names; the list is not imported",
    "materials.title": "no title column; not imported",
    "materials.provider": "no provider column; not imported",
    "materials.date": "no date column; not imported",
    "materials.passages": "passage text and ids are not stored, only the joined text hash",
    "materials.superseded_versions": "new schema keeps one version per material id (latest)",
    "material_token_maps": "reversible redaction maps are never copied; counted only",
    "claims.provider_role": "no column for attribution",
    "claims.observation_setting": "no column for observation setting",
    "claims.record_time": "no column for record time",
    "claims.event_time": "no column for event time",
    "claims.category": "no column for category",
    "claims.topic": "no column for topic",
    "claims.source_locator": "document version and passage id are kept only as a character span",
    "claims.superseded_versions": "new schema keeps one version per claim id (latest)",
    "claims.source_version_not_stored": "claim cites a material version other than the stored one",
    "evidence": "no evidence table; evidence rows are not imported",
    "claim_evidence_links": "no place for claim to evidence links",
    "dimensions": "no dimension table",
    "section_sentences": "no sentence table",
    "sentence_evidence_links": "no place for sentence to evidence links",
    "sections.template_version": "no column for template version",
    "sections.claim_ids": "no place for the claims a section cites",
    "sections.review_gate": "review gate is not stored with the section",
    "sections.reviewer": "no reviewer column",
    "sections.status_detail": "draft and needs_review both map to saved without approval",
    "sections.sentences": "no sentence table",
    "sections.superseded_versions": "new schema keeps one version per section (latest)",
    "staged_requests.purpose": "no purpose column",
    "staged_requests.data_tier": "no data tier column",
    "staged_requests.legacy_hash": "legacy hash covers other fields; hash recomputed over content",
    "staged_requests.identifier_categories": "no column for identifier categories",
    "staged_requests.source_ref_evidence_ids": "no place for evidence ids of source refs",
    "staged_requests.approval_mode": "no column for approval mode",
    "staged_requests.reviewer": "no column for reviewer",
    "staged_requests.approval_reason": "no column for approval reason",
    "staged_requests.prepared_at": "no timestamp columns on staged requests",
    "staged_requests.approved_at": "no timestamp columns on staged requests",
    "staged_requests.sent_at": "no timestamp columns on staged requests",
    "staged_requests.send_lock_owner": "lock owners are runtime state; not imported",
    "staged_requests.transition_lock_owner": "lock owners are runtime state; not imported",
    "staged_requests.status_invalidated": "invalidated maps to drafted; the distinction is lost",
    "audit_entries.object_type": "audit rows hold action, time and actor only",
    "audit_entries.object_id": "audit rows hold action, time and actor only",
    "audit_entries.content_hash": "audit rows hold action, time and actor only",
    "audit_entries.destination": "audit rows hold action, time and actor only",
    "audit_entries.item_count": "audit rows hold action, time and actor only",
    "audit_entries.value": "audit rows hold action, time and actor only",
    "audit_entries.legacy_chain_hashes": "chain is rebuilt; legacy hashes are not kept",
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
class _Snapshot:
    case: CaseRecord
    materials: Mapping[str, MaterialRecord]
    claims: Mapping[str, ClaimRecord]
    sections: Mapping[str, SectionRecord]
    staged: Mapping[str, StagedRequestRecord]
    audit: tuple[tuple[str, str, str], ...]  # (action, at, actor)


@dataclass(frozen=True)
class _Plan:
    snapshot: _Snapshot
    audit_times: tuple[datetime, ...]


def _parse_time(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise SourceError("source_invalid") from None


def _latest[T](
    rows: tuple[T, ...], key: Callable[[T], tuple[str, ...]], version: Callable[[T], int]
) -> list[T]:
    best: dict[tuple[str, ...], T] = {}
    for row in rows:
        k = key(row)
        if k not in best or version(row) > version(best[k]):
            best[k] = row
    return list(best.values())


def _joined(material: SrcMaterial) -> str:
    return "\n\n".join(text for _, text in material.passages)


def _span(material: SrcMaterial, passage_id: str) -> tuple[int, int]:
    offset = 0
    for pid, text in material.passages:
        if pid == passage_id:
            return offset, offset + len(text)
        offset += len(text) + 2
    raise SourceError("source_invalid")


def _plan_case(case: SrcCase, counter: Counter[str]) -> _Plan:
    cid = case.case_id
    latest_materials = _latest(case.materials, lambda m: (m.id,), lambda m: m.version)
    counter["materials.superseded_versions"] += len(case.materials) - len(latest_materials)
    stored_version = {m.id: m.version for m in latest_materials}
    by_version = {(m.id, m.version): m for m in case.materials}
    materials: dict[str, MaterialRecord] = {}
    for m in latest_materials:
        materials[m.id] = MaterialRecord(
            id=m.id,
            case_id=cid,
            version=m.version,
            kind=m.kind,
            text_hash=hashlib.sha256(_joined(m).encode("utf-8")).hexdigest(),
        )
        counter.update(m.unmapped)

    latest_claims = _latest(case.claims, lambda c: (c.id,), lambda c: c.version)
    counter["claims.superseded_versions"] += len(case.claims) - len(latest_claims)
    claims: dict[str, ClaimRecord] = {}
    for c in latest_claims:
        claims[c.id] = _claim_record(cid, c, by_version, stored_version, counter)
        counter.update(c.unmapped)

    latest_sections = _latest(
        case.sections, lambda s: (s.template_id, s.section_id), lambda s: s.version
    )
    counter["sections.superseded_versions"] += len(case.sections) - len(latest_sections)
    key_use = Counter(s.section_id for s in latest_sections)
    sections: dict[str, SectionRecord] = {}
    for s in latest_sections:
        record = _section_record(cid, s, key_use[s.section_id] > 1)
        sections[record.id] = record
        counter.update(s.unmapped)

    staged: dict[str, StagedRequestRecord] = {}
    for r in case.staged:
        state = _STATE_BY_STATUS.get(r.status)
        if state is None:
            raise SourceError("source_invalid")
        if r.status == "invalidated":
            counter["staged_requests.status_invalidated"] += 1
        staged[r.request_id] = StagedRequestRecord(
            id=r.request_id,
            case_id=cid,
            content=r.envelope,
            content_hash=content_hash(r.envelope),
            destination=r.destination,
            source_versions=tuple(
                (f"{kind}:{ref_id}", version) for kind, ref_id, version in r.refs
            ),
            state=state,
        )
        counter.update(r.unmapped)

    times = tuple(_parse_time(a.ts) for a in case.audit)
    for a in case.audit:
        counter.update(a.unmapped)
    audit = tuple(
        (a.action, t.isoformat(), AUDIT_ACTOR) for a, t in zip(case.audit, times, strict=True)
    )
    for name, count in case.unmapped:
        counter[name] += count

    created_at = _parse_time(case.created_at).isoformat()
    snapshot = _Snapshot(
        case=CaseRecord(id=cid, name=cid, created_at=created_at),
        materials=materials,
        claims=claims,
        sections=sections,
        staged=staged,
        audit=audit,
    )
    return _Plan(snapshot=snapshot, audit_times=times)


def _claim_record(
    cid: str,
    claim: SrcClaim,
    by_version: Mapping[tuple[str, int], SrcMaterial],
    stored_version: Mapping[str, int],
    counter: Counter[str],
) -> ClaimRecord:
    source = by_version.get((claim.source_document_id, claim.source_version))
    if source is None or claim.source_document_id not in stored_version:
        raise SourceError("source_invalid")
    if stored_version[claim.source_document_id] != claim.source_version:
        counter["claims.source_version_not_stored"] += 1
    return ClaimRecord(
        id=claim.id,
        case_id=cid,
        material_id=claim.source_document_id,
        span=_span(source, claim.source_passage_id),
        text=claim.text,
        status=claim.status,
    )


def _section_record(cid: str, section: SrcSection, shared_key: bool) -> SectionRecord:
    section_row_id = f"{section.template_id}.{section.section_id}"
    return SectionRecord(
        id=section_row_id,
        case_id=cid,
        key=section_row_id if shared_key else section.section_id,
        text=section.text,
        saved=section.status != "empty",
        approval=section.status == "approved",
        updated_at=_parse_time(section.updated_at).isoformat(),
    )


def _snapshot(store: CaseStore, case_id: str) -> _Snapshot | None:
    case = store.get_case(case_id)
    if case is None:
        return None
    return _Snapshot(
        case=case,
        materials={r.id: r for r in store.list_materials(case_id)},
        claims={r.id: r for r in store.list_claims(case_id)},
        sections={r.id: r for r in store.list_sections(case_id)},
        staged={r.id: r for r in store.list_staged(case_id)},
        audit=tuple((a.action, a.at, a.actor) for a in store.list_audit(case_id)),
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
            counter: Counter[str] = Counter()
            counter["audit_entries.unattached"] += bundle.unattached_audit_rows
            plans = [_plan_case(case, counter) for case in bundle.cases]
            written, present = self._write(plans)
        except LegacyImportError:
            raise
        except SourceError as error:
            raise self._abort(error.reason, kind, read) from None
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
            unmapped=_unmapped_items(counter),
            already_present=tuple(present),
        )

    def _abort(self, reason: str, kind: str, read: Mapping[str, int]) -> LegacyImportError:
        report = ImportReport(
            source_kind=kind,
            read=dict(read),
            written=dict.fromkeys(ENTITIES, 0),
            aborted_reason=reason,
        )
        return LegacyImportError(reason, report)

    def _write(self, plans: list[_Plan]) -> tuple[dict[str, int], list[str]]:
        written = dict.fromkeys(ENTITIES, 0)
        present: list[str] = []
        clock = _Clock()
        store = CaseStore(self._target, clock=clock)
        try:
            with store.batch():
                for plan in plans:
                    snap = plan.snapshot
                    existing = _snapshot(store, snap.case.id)
                    if existing is not None:
                        if existing != snap:
                            raise _ConflictError
                        present.append(snap.case.id)
                        continue
                    _write_case(store, clock, plan, written)
                    if _snapshot(store, snap.case.id) != snap:
                        raise _VerifyError
        finally:
            store.close()
        return written, present


def _write_case(store: CaseStore, clock: _Clock, plan: _Plan, written: dict[str, int]) -> None:
    snap = plan.snapshot
    cid = snap.case.id
    clock.now = datetime.fromisoformat(snap.case.created_at)
    store.create_case(cid, snap.case.name)
    written["cases"] += 1
    for m in snap.materials.values():
        store.add_material(cid, id=m.id, version=m.version, kind=m.kind, text_hash=m.text_hash)
        written["materials"] += 1
    for c in snap.claims.values():
        store.add_claim(
            cid, id=c.id, material_id=c.material_id, span=c.span, text=c.text, status=c.status
        )
        written["claims"] += 1
    for s in snap.sections.values():
        store.put_section(
            cid,
            id=s.id,
            key=s.key,
            text=s.text,
            saved=s.saved,
            approval=s.approval,
            updated_at=s.updated_at,
        )
        written["sections"] += 1
    for r in snap.staged.values():
        store.save_staged(
            cid,
            id=r.id,
            content=r.content,
            content_hash=r.content_hash,
            destination=r.destination,
            source_versions=r.source_versions,
            state=r.state,
        )
        written["staged_requests"] += 1
    for (action, _at, actor), when in zip(snap.audit, plan.audit_times, strict=True):
        clock.now = when
        _append(store, cid, action, actor)
        written["audit_entries"] += 1


def _append(store: CaseStore, case_id: str, action: str, actor: str) -> AuditRecord:
    return store.append_audit(case_id, action=action, actor=actor)


def _read_counts(bundle: SrcBundle) -> dict[str, int]:
    cases = bundle.cases
    return {
        "cases": len(cases),
        "materials": sum(len(c.materials) for c in cases),
        "claims": sum(len(c.claims) for c in cases),
        "sections": sum(len(c.sections) for c in cases),
        "staged_requests": sum(len(c.staged) for c in cases),
        "audit_entries": sum(len(c.audit) for c in cases) + bundle.unattached_audit_rows,
    }


def _unmapped_items(counter: Counter[str]) -> tuple[UnmappedItem, ...]:
    return tuple(
        UnmappedItem(field=name, count=count, note=NOTES[name])
        for name, count in sorted(counter.items())
        if count > 0
    )
