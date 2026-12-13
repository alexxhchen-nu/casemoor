// Pure view-model logic for the wired workbench (task 9.3). No React, no fetch.
import { ApiError } from './api'
import type {
  Claim,
  ClaimVerification,
  EgressRequest,
  EgressStatus,
  EvidenceItem,
  Material,
  SectionRecord,
  Status,
} from './api'
import { OFFLINE_MESSAGE, initialLoadErrorMessage, saveFailureMessage } from './copy'
import type { FlowState } from './components/primaryAction'
import type { SourceCardData } from './components/SourceInspector'

export const CASE_ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/
export const MATERIAL_ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/
export const DEFAULT_TEMPLATE_ID = 'intake-report'
export const APPROVAL_WORDING =
  'Approving this request only allows sending it. It is not clinical approval.'

export type RequestPhase = 'none' | 'prepared' | 'approved' | 'ended'

export function requestPhase(request: EgressRequest | null): RequestPhase {
  if (request === null) return 'none'
  if (request.status === 'prepared') return 'prepared'
  if (request.status === 'approved') return 'approved'
  return 'ended'
}

export interface FlowInput {
  dirty: boolean
  phase: RequestPhase
  status: Status
}

// Unsaved edits always come first: nothing is sent or approved over text that is not saved.
export function deriveFlow({ dirty, phase, status }: FlowInput): FlowState {
  if (dirty) return 'sent_unsaved_draft'
  if (phase === 'prepared') return 'request_prepared'
  if (phase === 'approved') return 'request_approved'
  if (status === 'approved') return 'approved'
  if (status === 'draft' || status === 'needs_review') return 'saved_unapproved'
  return 'idle'
}

// An edit after approval clears the approval at once; the server clears it on Save.
export function displayStatus(saved: SectionRecord | undefined, dirty: boolean, text: string): Status {
  const serverStatus = saved?.status ?? 'empty'
  if (dirty) return text.trim() === '' && serverStatus === 'empty' ? 'empty' : 'draft'
  if (serverStatus === 'approved') return 'approved'
  return (saved?.text ?? '') === '' ? 'empty' : serverStatus
}

export function approvedCount(statuses: readonly Status[]): number {
  return statuses.filter((s) => s === 'approved').length
}

// A section is dirty while it has an entry in the drafts map (typed edits or generated
// text). Save removes the entry; generated text is unsaved even if it equals the saved text.
export function isSectionDirty(drafts: Readonly<Record<string, string>>, sectionId: string): boolean {
  return Object.hasOwn(drafts, sectionId)
}

export const VERIFICATION_LABEL: Readonly<Record<ClaimVerification, string>> = {
  pending: 'Pending',
  verified: 'Verified',
  'conflict-viewed': 'Conflict viewed',
}

export function validateCaseId(value: string): string | null {
  const trimmed = value.trim()
  if (trimmed === '') return 'Enter a case ID.'
  if (!CASE_ID_PATTERN.test(trimmed)) {
    return 'Use letters, digits, hyphen or underscore, up to 64 characters, starting with a letter or digit.'
  }
  return null
}

export function validateMaterialId(value: string): string | null {
  if (!MATERIAL_ID_PATTERN.test(value.trim())) {
    return 'The material ID must be a short anonymous slug: letters, digits, hyphen or underscore.'
  }
  return null
}

export type ErrorContext = 'general' | 'upload' | 'prepare' | 'approve' | 'send' | 'save'

// Fixed, type-only wording. Server detail text is shown only when the server sent a
// reason code from the allowlist (KNOWN_REASONS); everything else is chosen here.
export function errorText(error: unknown, context: ErrorContext = 'general'): string {
  if (!(error instanceof ApiError)) return 'Something went wrong. Try again.'
  // Saving always ends in the fixed save-failure copy (ADR 0023), except for a 4xx
  // that carries an allowlisted message.
  if (context === 'save') return saveFailureMessage(error)
  if (error.serverMessage !== null) return error.serverMessage
  switch (error.status) {
    case 0:
      return OFFLINE_MESSAGE
    case 401:
      return 'The session is no longer valid. Reload the page.'
    case 403:
      return 'This server configuration does not allow that action.'
    case 404:
      return 'The item was not found. Reload the page.'
    case 409:
      return context === 'upload'
        ? 'Confirm that this case contains synthetic or public material only, then try again.'
        : 'That action no longer matches the current state. Reload and review before continuing.'
    case 413:
      return 'The file is too large. The limit is 10 MiB.'
    default:
      break
  }
  if (error.status >= 500) return 'The server could not complete the request. Nothing was changed.'
  switch (context) {
    case 'upload':
      return 'The material could not be added. Check the fields and the file type (.txt or .md).'
    case 'prepare':
      return 'A request could not be prepared for this section. Impressions and recommendations are written by the clinician and are not sent to the model.'
    case 'approve':
      return 'The approval was rejected. Prepare the request again and review it before approving.'
    default:
      return 'The request was refused. Check the entries and try again.'
  }
}

// Errors while the first load runs: an unreachable server reads as "not running" when the
// browser is online and as "offline" when it is not.
export function startupErrorText(error: unknown, online: boolean): string {
  if (error instanceof ApiError && error.status === 0) return initialLoadErrorMessage(online)
  return errorText(error)
}

export interface SendOutcome {
  kind: 'blocked' | 'uncertain' | 'failed'
  message: string
}

// A send that did not return text. Blocked and uncertain are final for that request.
export function sendOutcome(error: unknown): SendOutcome {
  const status = error instanceof ApiError ? error.status : 0
  if (status === 422) {
    return {
      kind: 'blocked',
      message:
        'The model output was blocked and nothing was added to the section. This request cannot be sent again.',
    }
  }
  if (status === 502 || status === 0) {
    return {
      kind: 'uncertain',
      message:
        'The send did not complete and its result is uncertain. This request cannot be sent again. Prepare a new request if you want to try again.',
    }
  }
  return { kind: 'failed', message: errorText(error, 'send') }
}

export const REQUEST_STATUS_TEXT: Readonly<Record<EgressStatus, string>> = {
  prepared: 'Prepared. Review the exact content below, then approve.',
  approved: 'Approved. Not sent yet.',
  sending: 'Sending.',
  sent: 'Sent. This request cannot be sent again.',
  send_interrupted:
    'Send interrupted. The result is uncertain and this request cannot be sent again.',
  blocked: 'Blocked. The model output was withheld. This request cannot be sent again.',
  invalidated: 'Invalidated because the source material changed. Prepare a new request.',
}

export const NO_DESTINATION_TEXT = 'None. Offline test transport, nothing leaves this computer.'

export function destinationText(request: EgressRequest): string {
  return request.provider_base_url === '' ? NO_DESTINATION_TEXT : request.provider_base_url
}

export function claimIdsForRequest(
  selection: readonly string[],
  claims: readonly Claim[],
): string[] {
  const known = new Set(claims.map((c) => c.id))
  return selection.filter((id) => known.has(id))
}

// Location is the paragraph's position among the material's passages. A page number is
// never composed because the stored text has none.
export function sourceCardFor(
  claim: Claim,
  materials: readonly Material[],
  evidence: readonly EvidenceItem[],
): SourceCardData | null {
  const material = materials.find((m) => m.id === claim.source_document_id)
  if (!material || material.version !== claim.source_version) return null
  const index = material.passages.findIndex((p) => p.id === claim.source_passage_id)
  const passage = material.passages[index]
  if (!passage) return null
  const quote = evidence.find((e) => claim.evidence_ids.includes(e.id) && passage.text.includes(e.quote))?.quote
  const card: SourceCardData = {
    id: claim.id,
    material: material.title,
    version: `v${String(claim.source_version)}`,
    location: `Paragraph ${String(index + 1)}`,
    passage: passage.text,
  }
  if (quote) card.highlight = quote
  return card
}

export function todayIso(now: Date = new Date()): string {
  return now.toISOString().slice(0, 10)
}
