// Typed client for the local psychtool server (psychtool_next.interfaces.server).
// Error bodies are never surfaced verbatim: an ApiError carries the HTTP status and,
// for the few routes that send one, a reason code from a closed allowlist plus the
// server's fixed message for that code (it never quotes input). ADR 0012.

export type Status = 'empty' | 'draft' | 'needs_review' | 'approved'
export type ClaimVerification = 'pending' | 'verified' | 'conflict-viewed'
export type ProviderRole = 'self_report' | 'other_report' | 'clinician_interpretation'
export type MaterialKind = 'case' | 'dims'

export interface WorkspaceRef {
  case_id: string
}
export interface WorkspaceInfo {
  case_id: string
  synthetic_confirmed: boolean
}
export interface TemplateSection {
  id: string
  title: string
  level: number
  required: boolean
  review_gate: string
}
export interface TemplateManifest {
  template_id: string
  version: number
  title: string
  sections: TemplateSection[]
}
export interface Passage {
  id: string
  text: string
}
export interface Material {
  id: string
  case_id: string
  version: number
  title: string
  provider: string
  date: string
  kind: string
  passages: Passage[]
}
export interface IdentifierFinding {
  category: string
  label: string
}
export interface UploadResult {
  material: Material
  identifier_findings: IdentifierFinding[]
  blocked_paragraphs: number
  blocked_reason?: string
  requires_human_review: boolean
}
export interface PasteInput {
  material_id: string
  title: string
  provider: string
  date: string
  text: string
  synthetic_confirmed: boolean
  kind?: MaterialKind
}
export interface Claim {
  id: string
  case_id: string
  version: number
  source_document_id: string
  source_version: number
  source_passage_id: string
  provider_role: ProviderRole
  observation_setting: string
  record_time: string
  event_time: string | null
  category: string
  topic: string
  text: string
  verification_status: ClaimVerification
  evidence_ids: string[]
}
export interface ClaimSuggestion {
  id: string
  source_document_id: string
  source_version: number
  source_passage_id: string
  source_text: string
  text: string
  provider_role: ProviderRole
  observation_setting: string
  record_time: string
  event_time: string | null
  category: string
  topic: string
  evidence_ids: string[]
}
export interface EvidenceItem {
  id: string
  quote: string
  material_id: string
  material_title: string
  material_version: number
  passage_id: string
}
export interface EvidenceResponse {
  items: EvidenceItem[]
  needs_extraction: boolean
}
export interface Sentence {
  sentence_id: string
  ordinal: number
  text: string
  evidence_ids: string[]
  state: string
}
export interface SectionRecord {
  section_id: string
  title: string
  review_gate: string
  required: boolean
  status: Status
  text: string
  claim_ids: string[]
  sentences: Sentence[]
  version: number
  reviewer?: string | null
}
export interface SectionSaveInput {
  template_id: string
  template_version: number
  text: string
  claim_ids: string[]
  status: Status
  reviewer?: string | null
}
export interface SectionSaved {
  section_id: string
  text: string
  claim_ids: string[]
  status: Status
  version: number
  reviewer: string | null
}
export interface PrepareInput {
  template_id: string
  template_version: number
  section_id: string
  claim_ids: string[]
  instructions: string
}
export type EgressStatus =
  | 'invalidated'
  | 'prepared'
  | 'approved'
  | 'sending'
  | 'sent'
  | 'send_interrupted'
  | 'blocked'
export interface SourceRef {
  kind: string
  id: string
  version: number
  evidence_ids: string[]
}
export interface EgressRequest {
  request_id: string
  workspace_id: string
  purpose: string
  data_tier: string
  provider_base_url: string
  model: string
  preview: string
  source_refs: SourceRef[]
  identifier_categories: string[]
  content_hash: string
  status: EgressStatus
  reviewer: string | null
}
export interface SendResult {
  request_id: string
  status: 'sent'
  text: string
}

export class ApiError extends Error {
  readonly status: number
  readonly reason: string | null
  readonly serverMessage: string | null
  constructor(status: number, reason: string | null = null, serverMessage: string | null = null) {
    super(status === 0 ? 'Connection failed.' : `Request failed (${String(status)}).`)
    this.name = 'ApiError'
    this.status = status
    this.reason = reason
    this.serverMessage = serverMessage
  }
}

// Reason codes the server may send with a fixed message (ingest_upload.UPLOAD_MESSAGES
// plus the egress protected_content refusal). Any other body is ignored.
export const KNOWN_REASONS: ReadonlySet<string> = new Set([
  'confirmation_required',
  'too_large',
  'unsupported_type',
  'scan_not_supported',
  'not_utf8',
  'empty',
  'invalid_material',
  'protected_content',
  'protected_check_failed',
  'identifier_check_failed',
])

const SESSION_HEADER = 'X-Psychtool-Token'
let cachedToken: string | null | undefined

// The server injects the per-start token as <meta name="psychtool-session">.
export function sessionToken(): string | null {
  if (cachedToken !== undefined) return cachedToken
  cachedToken = null
  if (typeof document !== 'undefined') {
    const content = document.querySelector<HTMLMetaElement>('meta[name="psychtool-session"]')?.content.trim()
    if (content) cachedToken = content
  }
  return cachedToken
}

/** Test hook: set or clear (undefined) the cached token. */
export function setSessionTokenForTest(token: string | null | undefined): void {
  cachedToken = token
}

function withToken(init: RequestInit): RequestInit {
  const token = sessionToken()
  if (!token) return init
  const headers = new Headers(init.headers)
  headers.set(SESSION_HEADER, token)
  return { ...init, headers }
}

async function readError(response: Response): Promise<ApiError> {
  let reason: string | null = null
  let message: string | null = null
  try {
    const body = (await response.json()) as { detail?: unknown; reason?: unknown }
    if (typeof body.reason === 'string' && KNOWN_REASONS.has(body.reason)) {
      reason = body.reason
      if (typeof body.detail === 'string') message = body.detail
    }
  } catch {
    // An unreadable body stays status-only.
  }
  return new ApiError(response.status, reason, message)
}

async function request<T>(url: string, init: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(url, withToken(init))
  } catch {
    throw new ApiError(0)
  }
  if (!response.ok) throw await readError(response)
  try {
    return (await response.json()) as T
  } catch {
    throw new ApiError(0)
  }
}

function json<T>(url: string, method: 'POST' | 'PUT', body: unknown): Promise<T> {
  return request<T>(url, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export function caseUrl(caseId: string): string {
  return `/api/workspaces/${encodeURIComponent(caseId)}`
}

export const listCases = (): Promise<WorkspaceRef[]> => request('/api/workspaces')
export const createCase = (caseId: string): Promise<WorkspaceRef> =>
  json('/api/workspaces', 'POST', { case_id: caseId })
export const getCase = (caseId: string): Promise<WorkspaceInfo> => request(caseUrl(caseId))
export const listTemplates = (): Promise<TemplateManifest[]> => request('/api/templates')
export const listMaterials = (caseId: string): Promise<Material[]> => request(`${caseUrl(caseId)}/materials`)
export const confirmSynthetic = (caseId: string): Promise<WorkspaceInfo> =>
  request(`${caseUrl(caseId)}/synthetic-confirmation`, { method: 'POST' })

export function pasteMaterial(caseId: string, input: PasteInput): Promise<UploadResult> {
  return json(`${caseUrl(caseId)}/materials/paste`, 'POST', input)
}

export interface UploadFields {
  material_id: string
  title: string
  provider: string
  date: string
}
export function uploadMaterial(caseId: string, file: File, fields: UploadFields): Promise<UploadResult> {
  const form = new FormData()
  form.set('file', file)
  form.set('material_id', fields.material_id)
  form.set('title', fields.title)
  form.set('provider', fields.provider)
  form.set('date', fields.date)
  return request(`${caseUrl(caseId)}/materials`, { method: 'POST', body: form })
}

export const listClaims = (caseId: string): Promise<Claim[]> => request(`${caseUrl(caseId)}/claims`)
export const getEvidence = (caseId: string): Promise<EvidenceResponse> =>
  request(`${caseUrl(caseId)}/evidence`)
export function suggestClaims(caseId: string, materialId: string, role: ProviderRole): Promise<ClaimSuggestion[]> {
  const query = new URLSearchParams({ provider_role: role }).toString()
  return request(`${caseUrl(caseId)}/materials/${encodeURIComponent(materialId)}/suggestions?${query}`)
}
export const acceptClaim = (caseId: string, suggestion: ClaimSuggestion): Promise<Claim> =>
  json(`${caseUrl(caseId)}/claims`, 'POST', suggestion)
export const setClaimStatus = (caseId: string, claimId: string, status: ClaimVerification): Promise<Claim> =>
  json(`${caseUrl(caseId)}/claims/${encodeURIComponent(claimId)}/status`, 'PUT', { status })

export const listSections = (caseId: string, templateId: string): Promise<SectionRecord[]> =>
  request(`${caseUrl(caseId)}/sections?${new URLSearchParams({ template_id: templateId }).toString()}`)
export const saveSection = (caseId: string, sectionId: string, input: SectionSaveInput): Promise<SectionSaved> =>
  json(`${caseUrl(caseId)}/sections/${encodeURIComponent(sectionId)}`, 'PUT', input)

export function prepareEgress(caseId: string, input: PrepareInput): Promise<EgressRequest> {
  return json(`${caseUrl(caseId)}/egress/prepare`, 'POST', { ...input, purpose: 'section_generation' })
}
export const getEgress = (caseId: string, requestId: string): Promise<EgressRequest> =>
  request(`${caseUrl(caseId)}/egress/${encodeURIComponent(requestId)}`)
// Approval binds the content hash the clinician was shown (R4.3).
export function approveEgress(
  caseId: string,
  requestId: string,
  contentHash: string,
  reviewer: string,
): Promise<EgressRequest> {
  return json(`${caseUrl(caseId)}/egress/${encodeURIComponent(requestId)}/approve`, 'POST', {
    content_hash: contentHash,
    reviewer,
  })
}
export const sendEgress = (caseId: string, requestId: string): Promise<SendResult> =>
  request(`${caseUrl(caseId)}/egress/${encodeURIComponent(requestId)}/send`, { method: 'POST' })
