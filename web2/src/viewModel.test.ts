import { expect, test } from 'bun:test'
import fc from 'fast-check'
import { ApiError } from './api'
import type { Claim, EgressRequest, EvidenceItem, Material, SectionRecord, Status } from './api'
import { FLOW_STATES, primaryAction } from './components/primaryAction'
import { OFFLINE_MESSAGE } from './copy'
import {
  NO_DESTINATION_TEXT,
  approvedCount,
  deriveFlow,
  destinationText,
  displayStatus,
  errorText,
  isSectionDirty,
  requestPhase,
  sendOutcome,
  sourceCardFor,
  validateCaseId,
} from './viewModel'
import type { RequestPhase } from './viewModel'

// Validates: Requirements 6.2, 6.6, 4.3

const STATUSES: readonly Status[] = ['empty', 'draft', 'needs_review', 'approved']
const PHASES: readonly RequestPhase[] = ['none', 'prepared', 'approved', 'ended']

function section(overrides: Partial<SectionRecord> = {}): SectionRecord {
  return {
    section_id: 'history',
    title: 'History',
    review_gate: 'standard',
    required: true,
    status: 'draft',
    text: 'Saved text.',
    claim_ids: [],
    sentences: [],
    version: 1,
    ...overrides,
  }
}

test('deriveFlow: each saved or request state maps to the expected step', () => {
  expect(deriveFlow({ dirty: false, phase: 'none', status: 'empty' })).toBe('idle')
  expect(deriveFlow({ dirty: false, phase: 'prepared', status: 'empty' })).toBe('request_prepared')
  expect(deriveFlow({ dirty: false, phase: 'approved', status: 'empty' })).toBe('request_approved')
  expect(deriveFlow({ dirty: true, phase: 'none', status: 'empty' })).toBe('sent_unsaved_draft')
  expect(deriveFlow({ dirty: false, phase: 'none', status: 'draft' })).toBe('saved_unapproved')
  expect(deriveFlow({ dirty: false, phase: 'none', status: 'needs_review' })).toBe('saved_unapproved')
  expect(deriveFlow({ dirty: false, phase: 'none', status: 'approved' })).toBe('approved')
})

test('deriveFlow: a finished request never offers another send', () => {
  for (const status of STATUSES) {
    const state = deriveFlow({ dirty: false, phase: 'ended', status })
    expect(primaryAction(state)).not.toBe('send_once')
    expect(primaryAction(state)).not.toBe('approve_request')
  }
})

test('deriveFlow: unsaved text always comes first and every input has exactly one primary action', () => {
  fc.assert(
    fc.property(fc.boolean(), fc.constantFrom(...PHASES), fc.constantFrom(...STATUSES), (dirty, phase, status) => {
      const state = deriveFlow({ dirty, phase, status })
      expect(FLOW_STATES).toContain(state)
      if (dirty) expect(primaryAction(state)).toBe('save_section')
      // Approving or sending never follows unsaved edits.
      if (dirty) expect(['approve_section', 'send_once', 'approve_request']).not.toContain(primaryAction(state))
    }),
  )
})

test('an edit after approval clears the approval at once', () => {
  const approved = section({ status: 'approved', text: 'Approved text.' })
  expect(displayStatus(approved, false, 'Approved text.')).toBe('approved')
  expect(displayStatus(approved, true, 'Approved text. More.')).toBe('draft')
})

test('displayStatus: empty text is empty, saved text keeps the server status', () => {
  expect(displayStatus(undefined, false, '')).toBe('empty')
  expect(displayStatus(section({ status: 'draft', text: '' }), false, '')).toBe('empty')
  expect(displayStatus(section({ status: 'needs_review' }), false, 'Saved text.')).toBe('needs_review')
  expect(displayStatus(undefined, true, 'typed')).toBe('draft')
  expect(displayStatus(undefined, true, '   ')).toBe('empty')
})

test('approvedCount counts approved statuses only', () => {
  expect(approvedCount(['approved', 'draft', 'approved', 'empty'])).toBe(2)
})

test('isSectionDirty is true only for sections with a draft entry', () => {
  expect(isSectionDirty({ history: '' }, 'history')).toBe(true)
  expect(isSectionDirty({ history: 'x' }, 'findings')).toBe(false)
})

test('requestPhase groups server statuses', () => {
  const make = (status: EgressRequest['status']): EgressRequest => ({
    request_id: 'r',
    workspace_id: 'c',
    purpose: 'section_generation',
    data_tier: 'synthetic',
    provider_base_url: '',
    model: '',
    preview: '',
    source_refs: [],
    identifier_categories: [],
    content_hash: 'h',
    status,
    reviewer: null,
  })
  expect(requestPhase(null)).toBe('none')
  expect(requestPhase(make('prepared'))).toBe('prepared')
  expect(requestPhase(make('approved'))).toBe('approved')
  for (const status of ['sent', 'send_interrupted', 'blocked', 'invalidated', 'sending'] as const) {
    expect(requestPhase(make(status))).toBe('ended')
  }
  expect(destinationText(make('prepared'))).toBe(NO_DESTINATION_TEXT)
  expect(destinationText({ ...make('prepared'), provider_base_url: 'http://127.0.0.1:9' })).toBe('http://127.0.0.1:9')
})

const material: Material = {
  id: 'm1',
  case_id: 'c1',
  version: 2,
  title: 'Parent interview',
  provider: 'P',
  date: '2026-01-01',
  kind: 'case',
  passages: [
    { id: 'p001', text: 'First paragraph.' },
    { id: 'p002', text: 'Mother reports that homework takes two hours.' },
  ],
}
const claim: Claim = {
  id: 'm1-v2-p002',
  case_id: 'c1',
  version: 1,
  source_document_id: 'm1',
  source_version: 2,
  source_passage_id: 'p002',
  provider_role: 'other_report',
  observation_setting: 'intake',
  record_time: '2026-01-01',
  event_time: null,
  category: 'source_statement',
  topic: 'general',
  text: 'Mother reports that homework takes two hours.',
  verification_status: 'pending',
  evidence_ids: ['ev1'],
}
const evidence: EvidenceItem = {
  id: 'ev1',
  quote: 'homework takes two hours',
  material_id: 'm1',
  material_title: 'Parent interview',
  material_version: 2,
  passage_id: 'p002',
}

test('sourceCardFor shows the real passage, paragraph position and quote highlight', () => {
  const card = sourceCardFor(claim, [material], [evidence])
  expect(card).not.toBeNull()
  expect(card?.passage).toBe('Mother reports that homework takes two hours.')
  expect(card?.material).toBe('Parent interview')
  expect(card?.version).toBe('v2')
  expect(card?.location).toBe('Paragraph 2')
  expect(card?.highlight).toBe('homework takes two hours')
})

test('sourceCardFor never composes a page number', () => {
  const card = sourceCardFor(claim, [material], [evidence])
  expect(JSON.stringify(card)).not.toMatch(/\bpage\b|\bp\.\s*\d/i)
})

test('sourceCardFor omits the highlight when the quote is not in the passage', () => {
  const card = sourceCardFor(claim, [material], [{ ...evidence, quote: 'not in the passage' }])
  expect(card?.highlight).toBeUndefined()
})

test('sourceCardFor returns null for a changed material version or a missing passage', () => {
  expect(sourceCardFor(claim, [{ ...material, version: 3 }], [evidence])).toBeNull()
  expect(sourceCardFor({ ...claim, source_passage_id: 'p999' }, [material], [evidence])).toBeNull()
  expect(sourceCardFor(claim, [], [evidence])).toBeNull()
})

test('errorText uses fixed wording and never the server body', () => {
  const hostile = new ApiError(400, null, null)
  expect(errorText(hostile, 'upload')).not.toContain('secret')
  expect(errorText(new ApiError(0))).toBe(OFFLINE_MESSAGE)
  expect(errorText(new ApiError(401))).toContain('Reload')
  expect(errorText(new ApiError(500))).toContain('Nothing was changed')
  expect(errorText(new ApiError(413), 'upload')).toContain('10 MiB')
  expect(errorText(new Error('boom with secret text'))).toBe('Something went wrong. Try again.')
})

test('errorText shows the fixed server message only when the client kept one', () => {
  expect(errorText(new ApiError(400, 'unsupported_type', 'Only .txt and .md files are supported.'), 'upload')).toBe(
    'Only .txt and .md files are supported.',
  )
})

test('sendOutcome: blocked and uncertain results say the request cannot be sent again', () => {
  const blocked = sendOutcome(new ApiError(422))
  expect(blocked.kind).toBe('blocked')
  expect(blocked.message).toContain('blocked')
  expect(blocked.message).toContain('cannot be sent again')
  for (const status of [502, 0]) {
    const uncertain = sendOutcome(new ApiError(status))
    expect(uncertain.kind).toBe('uncertain')
    expect(uncertain.message).toContain('uncertain')
    expect(uncertain.message).toContain('cannot be sent again')
    expect(uncertain.message).not.toMatch(/resend|retry/i)
  }
  expect(sendOutcome(new ApiError(409)).kind).toBe('failed')
})

test('validateCaseId accepts anonymous slugs and rejects the rest', () => {
  expect(validateCaseId('case-01')).toBeNull()
  expect(validateCaseId('')).not.toBeNull()
  expect(validateCaseId('has space')).not.toBeNull()
  expect(validateCaseId('-lead')).not.toBeNull()
  expect(validateCaseId('x'.repeat(65))).not.toBeNull()
})
