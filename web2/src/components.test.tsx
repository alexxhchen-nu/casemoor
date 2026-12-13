import { expect, test } from 'bun:test'
import fc from 'fast-check'
import { renderToStaticMarkup } from 'react-dom/server'
import { PrimaryActionBar } from './components/PrimaryActionBar'
import { FLOW_ACTIONS, FLOW_STATES, primaryAction } from './components/primaryAction'
import type { FlowAction, FlowState } from './components/primaryAction'
import { SectionEditor } from './components/SectionEditor'
import { SectionRail } from './components/SectionRail'
import { SourceCard, SourceInspector } from './components/SourceInspector'
import { StatusTag } from './components/StatusTag'
import type { Status } from './components/StatusTag'

// Validates: Requirements 6.2, 6.3, 6.6

const noop = () => undefined

test('StatusTag shows glyph and text label for every status', () => {
  const expected: Record<Status, [string, string]> = {
    empty: ['○', 'Empty'],
    draft: ['!', 'Draft'],
    needs_review: ['?', 'Needs review'],
    approved: ['✓', 'Approved'],
  }
  for (const [status, [glyph, label]] of Object.entries(expected) as [Status, [string, string]][]) {
    const html = renderToStaticMarkup(<StatusTag status={status} />)
    expect(html).toContain(`>${glyph}</span>${label}</span>`)
    expect(html).toContain(`status-tag--${status}`)
  }
})

test('SectionRail renders tags, active marker, approval count and one tab stop', () => {
  const html = renderToStaticMarkup(
    <SectionRail
      sections={[
        { id: 'a', title: 'Alpha', status: 'approved' },
        { id: 'b', title: 'Beta', status: 'draft' },
        { id: 'c', title: 'Gamma', status: 'empty' },
      ]}
      activeId="b"
      onSelect={noop}
    />,
  )
  expect(html).toContain('1 of 3 approved')
  expect(html.match(/aria-current="true"/g)).toHaveLength(1)
  expect(html).toMatch(/aria-current="true"[^>]*tabindex="0"[^>]*>.*?Beta/)
  expect(html.match(/tabindex="0"/g)).toHaveLength(1)
  expect(html.match(/tabindex="-1"/g)).toHaveLength(2)
  expect(html).toContain('Draft')
})

const claims = [
  { id: 'c-001', text: 'First claim.', status: 'approved' as const, checked: true },
  { id: 'c-002', text: 'Second claim.', status: 'needs_review' as const, checked: false },
]

function editorHtml(saved: boolean): string {
  return renderToStaticMarkup(
    <SectionEditor
      title="Reason for referral"
      value="Body text"
      onChange={noop}
      saved={saved}
      canSave={!saved}
      canApprove={false}
      onSave={noop}
      onApprove={noop}
      claims={claims}
      citations={[{ id: 'k1', label: '[c-001]', sourceId: 'c-001' }]}
      onToggleClaim={noop}
      onSelectSource={noop}
    />,
  )
}

test('SectionEditor has serif title, native textarea, toolbar, claim rows', () => {
  const html = editorHtml(true)
  expect(html).toContain('class="section-title"')
  expect(html).toMatch(/<textarea[^>]*>Body text<\/textarea>/)
  expect(html).toContain('role="toolbar"')
  expect(html).toContain('Save section')
  expect(html).toContain('Approve section')
  expect(html.match(/type="checkbox"/g)).toHaveLength(2)
  expect(html).toContain('class="claim-id">c-001<')
  expect(html).toContain('Needs review')
  expect(html).toContain('[c-001]')
  expect(html).not.toMatch(/export/i)
})

test('SectionEditor shows Saved or Unsaved changes, and stays enabled', () => {
  expect(editorHtml(true)).toContain('Saved</span>')
  expect(editorHtml(true)).not.toContain('Unsaved changes')
  expect(editorHtml(false)).toContain('Unsaved changes')
  expect(editorHtml(false)).not.toMatch(/<textarea[^>]*disabled/)
})

test('SourceCard shows material, version, location pill and highlighted quote', () => {
  const html = renderToStaticMarkup(
    <SourceCard
      source={{
        id: 's',
        material: 'Parent interview',
        version: 'v2',
        location: 'Paragraph 3',
        passage: 'Before the key words after.',
        highlight: 'key words',
      }}
    />,
  )
  expect(html).toContain('data-testid="source-location"')
  expect(html).toContain('Parent interview')
  expect(html).toContain('v2')
  expect(html).toContain('Before the <mark>key words</mark> after.')
})

test('SourceCard omits missing parts and never invents a page number', () => {
  const html = renderToStaticMarkup(<SourceCard source={{ id: 's', passage: 'Only text.' }} />)
  expect(html).not.toContain('source-location')
  expect(html).not.toContain('<dl')
  expect(html).not.toMatch(/page|\bp\.\s*\d/i)
  expect(html).not.toContain('<mark')
  expect(html).toContain('Only text.')
})

test('SourceInspector: empty hint without a source, Case slot in the Case tab', () => {
  const html = renderToStaticMarkup(<SourceInspector source={null} casePanel={<p>Case slot</p>} />)
  expect(html).toContain('empty-hint')
  expect(html).toContain('Select a claim or citation')
  expect(html).toContain('Case slot')
  expect(html).toMatch(/role="tab"[^>]*aria-selected="true"[^>]*>Source</)
})

test('primaryAction maps every flow state to its single action', () => {
  const expected: Record<FlowState, FlowAction> = {
    idle: 'prepare_request',
    request_prepared: 'approve_request',
    request_approved: 'send_once',
    sent_unsaved_draft: 'save_section',
    saved_unapproved: 'approve_section',
    approved: 'prepare_request',
  }
  for (const state of FLOW_STATES) expect(primaryAction(state)).toBe(expected[state])
})

test('PrimaryActionBar renders exactly one enabled primary button in every state', () => {
  fc.assert(
    fc.property(fc.constantFrom(...FLOW_STATES), (state) => {
      const html = renderToStaticMarkup(<PrimaryActionBar state={state} onAction={noop} />)
      const buttons = html.match(/<button[^>]*>/g) ?? []
      expect(buttons).toHaveLength(FLOW_ACTIONS.length)
      const enabledPrimary = buttons.filter((b) => b.includes('primary-button') && !b.includes('disabled'))
      expect(enabledPrimary).toHaveLength(1)
      expect(enabledPrimary[0]).toContain(`data-action="${primaryAction(state)}"`)
      expect(buttons.filter((b) => !b.includes('disabled'))).toHaveLength(1)
    }),
  )
})

test('request_prepared explains that approving a request is not clinical approval', () => {
  const html = renderToStaticMarkup(<PrimaryActionBar state="request_prepared" onAction={noop} />)
  expect(html).toContain('Approving this request only allows sending it. It is not clinical approval.')
  expect(html).not.toMatch(/export|hipaa/i)
})
