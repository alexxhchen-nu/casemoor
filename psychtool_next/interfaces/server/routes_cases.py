"""Routes for cases, materials, evidence, claims and names (same contract as the legacy API)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from psychtool_next.adapters.report_template_view import template_manifests
from psychtool_next.adapters.screening import LocalIdentifierProcessor, ProtectedContentScreen
from psychtool_next.adapters.store import CaseStore, StoreError
from psychtool_next.adapters.store_uploads import StoreUploads
from psychtool_next.application import claims as claim_use_cases
from psychtool_next.application.ingest_upload import (
    MAX_UPLOAD_BYTES,
    PROTECTED_CHECK_FAILED,
    PROTECTED_CONTENT,
    TOO_LARGE,
    UPLOAD_MESSAGES,
    IngestUpload,
    UploadRejected,
    UploadRequest,
)
from psychtool_next.domain.categorize import (
    CATEGORY_KEYS,
    ROLE_KEYS,
    RULES_VERSION,
    evidence_labels,
)
from psychtool_next.domain.extract import EXTRACTOR_NAME
from psychtool_next.interfaces.server import services
from psychtool_next.interfaces.server.context import (
    ACTOR,
    bound_case,
    config_of,
    egress_flow,
    open_store,
)

router = APIRouter()

CASE_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"
MATERIAL_KINDS = ("case", "dims")


class CreateCasePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(pattern=CASE_ID_PATTERN)


class PasteMaterialPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    material_id: str
    title: str
    provider: str
    date: str
    text: str
    synthetic_confirmed: bool = False
    kind: str = "case"


class EvidenceChoicePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: str | None = None
    role: str | None = None


class NamesPayload(BaseModel):
    names: list[str] = Field(default_factory=list)


class ClaimSuggestionPayload(BaseModel):
    id: str
    source_document_id: str
    source_version: int
    source_passage_id: str
    source_text: str
    text: str
    provider_role: Literal["self_report", "other_report", "clinician_interpretation"]
    observation_setting: str
    record_time: str
    event_time: str | None = None
    category: str = "source_statement"
    topic: str = "general"
    evidence_ids: list[str] = Field(default_factory=list)


class ClaimStatusPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["pending", "verified", "conflict-viewed"]


def _rejection(error: UploadRejected) -> JSONResponse:
    """Fixed, type-only body: the message and reason come from a closed vocabulary."""
    if error.reason == TOO_LARGE:
        status = 413
    elif error.reason == PROTECTED_CHECK_FAILED:
        status = 503
    elif error.reason == "confirmation_required":
        status = 409
    else:
        status = 400
    return JSONResponse(
        status_code=status,
        content={"detail": UPLOAD_MESSAGES[error.reason], "reason": error.reason},
    )


def _ingest(
    store: CaseStore,
    case_id: str,
    synthetic_confirmed: bool,
    *,
    material_id: str,
    filename: str,
    data: bytes,
    title: str,
    provider: str,
    date: str,
    kind: str,
) -> dict[str, Any] | JSONResponse:
    """Validate, screen, mask, store, then refresh evidence. One upload, one result."""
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
                filename=filename,
                data=data,
                title=title,
                provider=provider,
                date=date,
                case_synthetic_confirmed=synthetic_confirmed,
                kind=kind,
            )
        )
    except UploadRejected as error:
        return _rejection(error)
    record = store.get_material(case_id, result.material_id)
    if record is None:  # pragma: no cover - persisted one line above
        raise HTTPException(status_code=503, detail="import unavailable")
    return {
        "record": record,
        "findings": [{"category": f.category, "label": f.label} for f in result.findings],
        "blocked": result.blocked_count,
    }


def _upload_response(store: CaseStore, case_id: str, outcome: dict[str, Any]) -> dict[str, Any]:
    record = outcome["record"]
    services.refresh_after_import(store, case_id, record.id)
    body: dict[str, Any] = {
        "material": services.material_view(store, case_id, record),
        "identifier_findings": outcome["findings"],
        "blocked_paragraphs": outcome["blocked"],
        "requires_human_review": True,
    }
    if outcome["blocked"]:
        body["blocked_reason"] = UPLOAD_MESSAGES[PROTECTED_CONTENT]
    return body


@router.get("/api/health")
def health() -> dict[str, str]:
    from psychtool_next import __version__

    return {"status": "ok", "version": __version__}


@router.get("/api/templates")
def templates() -> list[dict[str, object]]:
    return template_manifests()


@router.get("/api/workspaces")
def workspaces(request: Request) -> list[dict[str, str]]:
    with open_store(config_of(request)) as store:
        return [{"case_id": c.id} for c in store.list_cases()]


@router.post("/api/workspaces", status_code=201)
def create_workspace(request: Request, body: CreateCasePayload) -> dict[str, str]:
    with open_store(config_of(request)) as store:
        if store.get_case(body.case_id) is not None:
            raise HTTPException(status_code=409, detail="case already exists")
        store.create_case(body.case_id, body.case_id)
    return {"case_id": body.case_id}


@router.post("/api/workspaces/{case_id}/synthetic-confirmation")
def confirm_synthetic(request: Request, case_id: str) -> dict[str, object]:
    with open_store(config_of(request)) as store:
        bound_case(store, case_id)
        store.confirm_synthetic(case_id)
    return {"case_id": case_id, "synthetic_confirmed": True}


@router.get("/api/workspaces/{case_id}")
def workspace(request: Request, case_id: str) -> dict[str, object]:
    with open_store(config_of(request)) as store:
        record = bound_case(store, case_id)
    return {"case_id": case_id, "synthetic_confirmed": record.synthetic_confirmed_at is not None}


@router.get("/api/workspaces/{case_id}/materials")
def materials(request: Request, case_id: str) -> list[dict[str, Any]]:
    with open_store(config_of(request)) as store:
        bound_case(store, case_id)
        return [services.material_view(store, case_id, m) for m in store.list_materials(case_id)]


@router.post("/api/workspaces/{case_id}/materials")
async def upload_material(
    request: Request,
    case_id: str,
    file: Annotated[UploadFile, File()],
    material_id: Annotated[str, Form()],
    title: Annotated[str, Form()],
    provider: Annotated[str, Form()],
    date: Annotated[str, Form()],
    kind: Annotated[str, Form()] = "case",
) -> Any:
    # One byte past the limit is enough to tell the use case the file is too large.
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    filename = file.filename or ""
    config = config_of(request)

    def work() -> Any:
        with open_store(config) as store:
            record = bound_case(store, case_id)
            if kind not in MATERIAL_KINDS:
                raise HTTPException(status_code=400, detail="invalid material kind")
            outcome = _ingest(
                store,
                case_id,
                record.synthetic_confirmed_at is not None,
                material_id=material_id,
                filename=filename,
                data=data,
                title=title,
                provider=provider,
                date=date,
                kind=kind,
            )
            if isinstance(outcome, JSONResponse):
                return outcome
            return _upload_response(store, case_id, outcome)

    return await run_in_threadpool(work)


@router.post("/api/workspaces/{case_id}/materials/paste")
def paste_material(request: Request, case_id: str, body: PasteMaterialPayload) -> Any:
    with open_store(config_of(request)) as store:
        bound_case(store, case_id)
        if not body.synthetic_confirmed:
            raise HTTPException(
                status_code=400, detail="pasted text must be confirmed as synthetic"
            )
        if body.kind not in MATERIAL_KINDS:
            raise HTTPException(status_code=400, detail="invalid material kind")
        outcome = _ingest(
            store,
            case_id,
            True,
            material_id=body.material_id,
            filename="pasted-synthetic-text.txt",
            data=body.text.encode("utf-8"),
            title=body.title,
            provider=body.provider,
            date=body.date,
            kind=body.kind,
        )
        if isinstance(outcome, JSONResponse):
            return outcome
        # A confirmed paste is itself the per-case confirmation (ADR 0012).
        store.confirm_synthetic(case_id)
        return _upload_response(store, case_id, outcome)


@router.get("/api/workspaces/{case_id}/claims")
def claims(request: Request, case_id: str) -> list[dict[str, Any]]:
    with open_store(config_of(request)) as store:
        bound_case(store, case_id)
        return [services.claim_view(c) for c in store.list_claims(case_id)]


@router.get("/api/workspaces/{case_id}/evidence")
def evidence(request: Request, case_id: str) -> dict[str, Any]:
    with open_store(config_of(request)) as store:
        bound_case(store, case_id)
        return {
            "extractor": EXTRACTOR_NAME,
            "rules_version": RULES_VERSION,
            "items": services.evidence_items(store, case_id),
            "needs_extraction": services.evidence_needs_extraction(store, case_id),
        }


@router.post("/api/workspaces/{case_id}/evidence/refresh")
def refresh_evidence(request: Request, case_id: str) -> dict[str, Any]:
    with open_store(config_of(request)) as store:
        bound_case(store, case_id)
        counts, dropped = services.refresh_evidence(store, case_id)
        return {
            "extractor": EXTRACTOR_NAME,
            "rules_version": RULES_VERSION,
            "materials": counts,
            "dropped": dropped,
            "needs_extraction": services.evidence_needs_extraction(store, case_id),
        }


@router.put("/api/workspaces/{case_id}/evidence/{evidence_id}")
def put_evidence(
    request: Request, case_id: str, evidence_id: str, body: EvidenceChoicePayload
) -> dict[str, Any]:
    given = body.model_fields_set
    invalid = HTTPException(status_code=400, detail="invalid evidence choice")
    if "category" not in given and "role" not in given:
        raise invalid
    if body.category is not None and body.category not in CATEGORY_KEYS:
        raise invalid
    if body.role is not None and body.role not in ROLE_KEYS:
        raise invalid
    with open_store(config_of(request)) as store:
        bound_case(store, case_id)
        try:
            row, invalidation = services.set_evidence_choice(
                store,
                egress_flow(store),
                case_id,
                evidence_id,
                category=body.category,
                role=body.role,
                set_category="category" in given,
                set_role="role" in given,
            )
        except KeyError:
            raise HTTPException(status_code=404, detail="evidence not found") from None
        except StoreError:
            raise invalid from None
    category_labels, role_labels = evidence_labels()
    view = services.evidence_choice_view(row)
    return {
        **view,
        "category_label": category_labels.get(view["category"], view["category"]),
        "role_label": role_labels.get(view["role"], view["role"]),
        "invalidation": invalidation,
    }


@router.get("/api/workspaces/{case_id}/materials/{material_id}/suggestions")
def claim_suggestions(
    request: Request, case_id: str, material_id: str, provider_role: str
) -> list[dict[str, Any]]:
    with open_store(config_of(request)) as store:
        bound_case(store, case_id)
        try:
            return services.suggest_claims(store, case_id, material_id, provider_role)
        except (ValueError, StoreError):
            raise HTTPException(status_code=400, detail="invalid request") from None


@router.post("/api/workspaces/{case_id}/claims")
def accept_claim(request: Request, case_id: str, body: ClaimSuggestionPayload) -> dict[str, Any]:
    with open_store(config_of(request)) as store:
        bound_case(store, case_id)
        try:
            claim_id = claim_use_cases.accept_claim(store, case_id, body.model_dump(), actor=ACTOR)
        except (ValueError, KeyError, StoreError):
            raise HTTPException(status_code=400, detail="invalid claim") from None
        claim = store.get_claim(case_id, claim_id)
        if claim is None:  # pragma: no cover - read back right after the write
            raise HTTPException(status_code=400, detail="invalid claim")
        return services.claim_view(claim)


@router.put("/api/workspaces/{case_id}/claims/{claim_id}/status")
def put_claim_status(
    request: Request, case_id: str, claim_id: str, body: ClaimStatusPayload
) -> dict[str, Any]:
    """Mark a claim pending, verified or conflict-viewed (additive, task 9.3)."""
    with open_store(config_of(request)) as store:
        bound_case(store, case_id)
        if store.get_claim(case_id, claim_id) is None:
            raise HTTPException(status_code=404, detail="claim not found")
        with store.batch():
            store.set_claim_status(case_id, claim_id, body.status)
            store.append_audit(
                case_id,
                action="claim.set_status",
                actor=ACTOR,
                object_type="claim",
                object_id=claim_id,
                value=body.status,
            )
        claim = store.get_claim(case_id, claim_id)
        if claim is None:  # pragma: no cover - read back right after the write
            raise HTTPException(status_code=404, detail="claim not found")
        return services.claim_view(claim)


@router.get("/api/workspaces/{case_id}/names")
def names(request: Request, case_id: str) -> dict[str, list[str]]:
    with open_store(config_of(request)) as store:
        bound_case(store, case_id)
        return {"names": store.list_known_names(case_id)}


@router.put("/api/workspaces/{case_id}/names")
def put_names(request: Request, case_id: str, body: NamesPayload) -> dict[str, list[str]]:
    with open_store(config_of(request)) as store:
        bound_case(store, case_id)
        store.set_known_names(case_id, body.names)
        return {"names": store.list_known_names(case_id)}
