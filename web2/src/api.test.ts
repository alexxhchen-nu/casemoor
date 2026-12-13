import { afterEach, beforeEach, expect, test } from 'bun:test'
import * as api from './api'

// Validates: Requirements 6.2, 6.6, 4.3
// The client is exercised against a mocked fetch; no server is involved.

interface Call {
  url: string
  init: RequestInit
}
const realFetch = globalThis.fetch
let calls: Call[] = []

function mockFetch(respond: (call: Call) => Response | Promise<Response>): void {
  const mock = async (input: Parameters<typeof fetch>[0], init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
    const call: Call = { url, init: init ?? {} }
    calls.push(call)
    return respond(call)
  }
  globalThis.fetch = mock as unknown as typeof fetch
}
const ok = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

function bodyOf(call: Call | undefined): unknown {
  return JSON.parse(call?.init.body as string)
}

function header(call: Call | undefined, name: string): string | null {
  return new Headers(call?.init.headers).get(name)
}

beforeEach(() => {
  calls = []
  api.setSessionTokenForTest('tok-123')
})
afterEach(() => {
  globalThis.fetch = realFetch
  api.setSessionTokenForTest(undefined)
})

test('every request carries the session token header', async () => {
  mockFetch(() => ok([]))
  await api.listCases()
  expect(header(calls[0], 'X-Psychtool-Token')).toBe('tok-123')
})

test('no token header when the page has no session token', async () => {
  api.setSessionTokenForTest(null)
  mockFetch(() => ok([]))
  await api.listCases()
  expect(header(calls[0], 'X-Psychtool-Token')).toBeNull()
})

test('createCase posts JSON to /api/workspaces', async () => {
  mockFetch(() => ok({ case_id: 'c1' }, 201))
  const result = await api.createCase('c1')
  expect(result.case_id).toBe('c1')
  expect(calls[0]?.url).toBe('/api/workspaces')
  expect(calls[0]?.init.method).toBe('POST')
  expect(header(calls[0], 'Content-Type')).toBe('application/json')
  expect(bodyOf(calls[0])).toEqual({ case_id: 'c1' })
})

test('case ids and section ids are URL-encoded in paths', async () => {
  mockFetch(() => ok({}))
  await api.getCase('a b/c')
  expect(calls[0]?.url).toBe('/api/workspaces/a%20b%2Fc')
  await api.listSections('c1', 'intake-report')
  expect(calls[1]?.url).toBe('/api/workspaces/c1/sections?template_id=intake-report')
})

test('prepareEgress adds the section_generation purpose and sends the claim ids', async () => {
  mockFetch(() => ok({ request_id: 'r1' }))
  await api.prepareEgress('c1', {
    template_id: 'intake-report',
    template_version: 1,
    section_id: 'history',
    claim_ids: ['m1-v1-p001'],
    instructions: '',
  })
  expect(calls[0]?.url).toBe('/api/workspaces/c1/egress/prepare')
  expect(bodyOf(calls[0])).toEqual({
    template_id: 'intake-report',
    template_version: 1,
    section_id: 'history',
    claim_ids: ['m1-v1-p001'],
    instructions: '',
    purpose: 'section_generation',
  })
})

test('approveEgress binds the content hash and the reviewer, and does not send', async () => {
  mockFetch(() => ok({ status: 'approved' }))
  await api.approveEgress('c1', 'r/1', 'abc123', 'Dr Example')
  expect(calls).toHaveLength(1)
  expect(calls[0]?.url).toBe('/api/workspaces/c1/egress/r%2F1/approve')
  expect(bodyOf(calls[0])).toEqual({ content_hash: 'abc123', reviewer: 'Dr Example' })
})

test('sendEgress is a POST with no body to the send path only', async () => {
  mockFetch(() => ok({ request_id: 'r1', status: 'sent', text: 'hello' }))
  const result = await api.sendEgress('c1', 'r1')
  expect(result.text).toBe('hello')
  expect(calls[0]?.url).toBe('/api/workspaces/c1/egress/r1/send')
  expect(calls[0]?.init.method).toBe('POST')
  expect(calls[0]?.init.body).toBeUndefined()
})

test('saveSection PUTs the text, claims and status', async () => {
  mockFetch(() => ok({ section_id: 'history' }))
  await api.saveSection('c1', 'history', {
    template_id: 'intake-report',
    template_version: 1,
    text: 'Body',
    claim_ids: ['k1'],
    status: 'approved',
    reviewer: 'R',
  })
  expect(calls[0]?.init.method).toBe('PUT')
  expect(calls[0]?.url).toBe('/api/workspaces/c1/sections/history')
  expect(bodyOf(calls[0])).toMatchObject({ text: 'Body', status: 'approved', reviewer: 'R' })
})

test('setClaimStatus PUTs the status to the claim status path', async () => {
  mockFetch(() => ok({ id: 'k1' }))
  await api.setClaimStatus('c1', 'k1', 'verified')
  expect(calls[0]?.url).toBe('/api/workspaces/c1/claims/k1/status')
  expect(calls[0]?.init.method).toBe('PUT')
  expect(bodyOf(calls[0])).toEqual({ status: 'verified' })
})

test('suggestClaims puts the provider role in the query string', async () => {
  mockFetch(() => ok([]))
  await api.suggestClaims('c1', 'm1', 'self_report')
  expect(calls[0]?.url).toBe('/api/workspaces/c1/materials/m1/suggestions?provider_role=self_report')
})

test('uploadMaterial sends multipart form data and leaves Content-Type to the browser', async () => {
  mockFetch(() => ok({ material: { id: 'm1' } }))
  const file = new File(['text'], 'note.txt', { type: 'text/plain' })
  await api.uploadMaterial('c1', file, { material_id: 'm1', title: 'T', provider: 'P', date: '2026-01-02' })
  const body = calls[0]?.init.body
  expect(body).toBeInstanceOf(FormData)
  const form = body as FormData
  expect(form.get('material_id')).toBe('m1')
  expect(form.get('date')).toBe('2026-01-02')
  expect(form.get('file')).toBeInstanceOf(File)
  expect(header(calls[0], 'Content-Type')).toBeNull()
})

test('an allowlisted upload rejection keeps its fixed message and reason', async () => {
  mockFetch(() => ok({ detail: 'Only .txt and .md files are supported.', reason: 'unsupported_type' }, 400))
  const error = await api.pasteMaterial('c1', {
    material_id: 'm1',
    title: 't',
    provider: 'p',
    date: '2026-01-01',
    text: 'x',
    synthetic_confirmed: true,
  }).catch((e: unknown) => e)
  expect(error).toBeInstanceOf(api.ApiError)
  const apiError = error as api.ApiError
  expect(apiError.status).toBe(400)
  expect(apiError.reason).toBe('unsupported_type')
  expect(apiError.serverMessage).toBe('Only .txt and .md files are supported.')
})

test('an error body with an unknown reason is never surfaced', async () => {
  mockFetch(() => ok({ detail: 'secret echoed text 123', reason: 'made_up' }, 400))
  const error = (await api.listCases().catch((e: unknown) => e)) as api.ApiError
  expect(error.serverMessage).toBeNull()
  expect(error.reason).toBeNull()
  expect(error.message).toBe('Request failed (400).')
  expect(error.message).not.toContain('secret')
})

test('a plain detail without a reason is never surfaced', async () => {
  mockFetch(() => ok({ detail: 'echoed input text' }, 400))
  const error = (await api.getCase('c1').catch((e: unknown) => e)) as api.ApiError
  expect(error.serverMessage).toBeNull()
})

test('a network failure becomes status 0', async () => {
  mockFetch(() => {
    throw new TypeError('fetch failed: secret detail')
  })
  const error = (await api.listCases().catch((e: unknown) => e)) as api.ApiError
  expect(error.status).toBe(0)
  expect(error.message).toBe('Connection failed.')
})

test('send errors keep their HTTP status for the view model', async () => {
  for (const status of [409, 422, 502]) {
    mockFetch(() => ok({ detail: 'fixed' }, status))
    const error = (await api.sendEgress('c1', 'r1').catch((e: unknown) => e)) as api.ApiError
    expect(error.status).toBe(status)
  }
})
