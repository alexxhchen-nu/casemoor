"""Section routes: states, save, citation check, and the retired generate route."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from psychtool_next.adapters.report_template_view import (
    TemplateNotFound,
    TemplateView,
    load_template_view,
)
from psychtool_next.adapters.store import NewSentence, StoreError
from psychtool_next.domain.citecheck import CiteSentence, cite_check
from psychtool_next.domain.section import SectionError, SectionState
from psychtool_next.interfaces.server import services
from psychtool_next.interfaces.server.context import ACTOR, bound_case, config_of, open_store

router = APIRouter()

DEFAULT_BLOCK_REASON = "draft_blocked"


class SentencePayload(BaseModel):
    sentence_id: str
    ordinal: int = Field(ge=1)
    text: str
    evidence_ids: list[str] = Field(default_factory=list)
    state: str = "needs_review"


class SectionPayload(BaseModel):
    template_id: str
    template_version: int
    text: str = ""
    claim_ids: list[str] = Field(default_factory=list)
    status: Literal["empty", "draft", "needs_review", "approved"] = "draft"
    reviewer: str | None = None
    sentences: list[SentencePayload] | None = None


class CiteCheckPayload(BaseModel):
    text: str = ""
    template_id: str = "intake-report"
    claim_ids: list[str] = Field(default_factory=list)
    sentences: list[SentencePayload] | None = None


def _template(template_id: str) -> TemplateView:
    try:
        return load_template_view(template_id)
    except TemplateNotFound:
        raise HTTPException(status_code=400, detail="invalid section") from None


def _cite_sentences(
    sentences: list[SentencePayload] | None,
) -> list[CiteSentence] | None:
    if sentences is None:
        return None
    return [
        CiteSentence(s.sentence_id, s.ordinal, s.text, tuple(s.evidence_ids), s.state)
        for s in sentences
    ]


@router.get("/api/workspaces/{case_id}/sections")
def sections(request: Request, case_id: str, template_id: str) -> list[dict[str, Any]]:
    try:
        template = load_template_view(template_id)
    except TemplateNotFound:
        raise HTTPException(status_code=404, detail="template not found") from None
    out: list[dict[str, Any]] = []
    with open_store(config_of(request)) as store:
        bound_case(store, case_id)
        for section in template.sections:
            record = store.get_section(case_id, section.id)
            base = {
                "section_id": section.id,
                "title": section.title,
                "review_gate": section.review_gate,
                "required": section.required,
            }
            if record is None:
                out.append(
                    {
                        **base,
                        "status": "empty",
                        "text": "",
                        "claim_ids": [],
                        "sentences": [],
                        "version": 0,
                    }
                )
                continue
            out.append(
                {
                    **base,
                    "review_gate": record.review_gate,
                    "status": services.section_status(record),
                    "text": record.text,
                    "claim_ids": list(record.claim_ids),
                    "sentences": services.sentence_views(store, case_id, record.id),
                    "version": record.version,
                    "reviewer": record.reviewer,
                }
            )
    return out


@router.put("/api/workspaces/{case_id}/sections/{section_id}")
def put_section(
    request: Request, case_id: str, section_id: str, body: SectionPayload
) -> dict[str, Any]:
    invalid = HTTPException(status_code=400, detail="invalid section")
    template = _template(body.template_id)
    if template.version != body.template_version:
        raise invalid
    definition = next((s for s in template.sections if s.id == section_id), None)
    if definition is None:
        raise invalid
    reviewer = (body.reviewer or "").strip() or None
    with open_store(config_of(request)) as store:
        bound_case(store, case_id)
        claim_ids = list(dict.fromkeys(body.claim_ids))
        if any(store.get_claim(case_id, c) is None for c in claim_ids):
            raise invalid
        # Domain rules: saved text; approval needs saved, non-empty text and, for a
        # licensed-clinician gate, a reviewer. A returned-for-review section keeps
        # its reviewer; a plain draft does not.
        state = SectionState(key=section_id, review_gate=_gate(definition.review_gate))
        state = state.edit(body.text).save()
        try:
            if body.status == "approved":
                state = state.approve(reviewer)
            elif body.status == "needs_review":
                state = replace(state, reviewer=reviewer)
        except SectionError:
            raise invalid from None
        try:
            verdict = cite_check(
                section_id=section_id,
                title=definition.title,
                text=body.text,
                clinician_authored=definition.clinician_authored,
                provided=_cite_sentences(body.sentences),
                **services.cite_inputs(store, case_id, section_id),
            )
        except (KeyError, ValueError):
            raise invalid from None
        if verdict.blocked:
            raise HTTPException(status_code=400, detail=verdict.detail or DEFAULT_BLOCK_REASON)
        existing = store.get_section(case_id, section_id)
        version = 1 if existing is None else existing.version + 1
        try:
            with store.batch():
                record = store.put_section(
                    case_id,
                    id=section_id if existing is None else existing.id,
                    key=section_id,
                    text=body.text,
                    saved=True,
                    approval=state.approved,
                    updated_at=services.utc_now(),
                    version=version,
                    template_version=template.version,
                    review_gate=state.review_gate,
                    reviewer=state.reviewer,
                    claim_ids=claim_ids,
                )
                store.replace_sentences(
                    case_id,
                    record.id,
                    [
                        NewSentence(
                            id=s.sentence_id,
                            ordinal=s.ordinal,
                            text=s.text,
                            state=s.state,
                            evidence_ids=s.evidence_ids,
                        )
                        for s in verdict.sentences
                    ],
                    section_version=version,
                )
                store.append_audit(
                    case_id,
                    action="section.save",
                    actor=ACTOR,
                    object_type="section",
                    object_id=record.id,
                )
        except StoreError:
            raise invalid from None
        return services.section_view(store, case_id, body.template_id, record)


@router.post("/api/workspaces/{case_id}/sections/{section_id}/citecheck")
def post_citecheck(
    request: Request, case_id: str, section_id: str, body: CiteCheckPayload
) -> dict[str, Any]:
    """Annotate a draft without writing. A blocked result is still HTTP 200."""
    invalid = HTTPException(status_code=400, detail="invalid section")
    template = _template(body.template_id)
    definition = next((s for s in template.sections if s.id == section_id), None)
    if definition is None:
        raise invalid
    with open_store(config_of(request)) as store:
        bound_case(store, case_id)
        try:
            verdict = cite_check(
                section_id=section_id,
                title=definition.title,
                text=body.text,
                clinician_authored=definition.clinician_authored,
                provided=_cite_sentences(body.sentences),
                **services.cite_inputs(store, case_id, section_id),
            )
        except (KeyError, ValueError):
            raise invalid from None
    return {
        "sentences": [
            {
                "sentence_id": s.sentence_id,
                "ordinal": s.ordinal,
                "text": s.text,
                "evidence_ids": list(s.evidence_ids),
                "state": s.state,
            }
            for s in verdict.sentences
        ],
        "blocked": verdict.blocked,
        "detail": verdict.detail,
    }


@router.post("/api/workspaces/{case_id}/sections/{section_id}/generate")
def generate(request: Request, case_id: str, section_id: str) -> None:
    """Direct generation is gone: use egress prepare, approve and send."""
    _ = section_id
    with open_store(config_of(request)) as store:
        bound_case(store, case_id)
    raise HTTPException(
        status_code=410,
        detail="Direct generation is gone; use egress prepare, approve, and send.",
    )


def _gate(value: str) -> Literal["standard", "licensed_clinician"]:
    return "licensed_clinician" if value == "licensed_clinician" else "standard"
