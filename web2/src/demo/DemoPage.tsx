import { useState } from 'react'
import { PrivacyBanner } from '../components/PrivacyBanner'
import { PrimaryActionBar } from '../components/PrimaryActionBar'
import { FLOW_STATES } from '../components/primaryAction'
import type { FlowAction, FlowState } from '../components/primaryAction'
import { SectionEditor } from '../components/SectionEditor'
import type { ClaimRowData } from '../components/SectionEditor'
import { SectionRail } from '../components/SectionRail'
import type { RailSection } from '../components/SectionRail'
import { SourceInspector } from '../components/SourceInspector'
import type { SourceCardData } from '../components/SourceInspector'
import type { Status } from '../components/StatusTag'

// Demo fixture for component e2e (task 9.2). Synthetic text only. Served at
// /demo.html and labelled as a demo; the product entry (index.html) never imports it.
const SOURCES: Record<string, SourceCardData> = {
  'c-001': {
    id: 'c-001',
    material: 'Parent interview',
    version: 'v1',
    location: 'Paragraph 3',
    passage: 'Mother reports that homework takes about two hours each evening.',
    highlight: 'homework takes about two hours',
  },
  'c-002': {
    id: 'c-002',
    material: 'School report',
    passage: 'Teacher notes frequent difficulty finishing seatwork.',
    highlight: 'difficulty finishing seatwork',
  },
  'c-003': { id: 'c-003', passage: 'Sleep onset is described as late on school nights.' },
}

const CLAIMS: readonly Omit<ClaimRowData, 'checked'>[] = [
  { id: 'c-001', text: 'Homework takes about two hours each evening.', status: 'approved' },
  { id: 'c-002', text: 'Seatwork is often left unfinished.', status: 'needs_review' },
  { id: 'c-003', text: 'Sleep onset is late on school nights.', status: 'draft' },
]

const TITLES: Record<string, string> = {
  referral: 'Reason for referral',
  history: 'Background history',
  observations: 'Behavioral observations',
}

function activeStatus(flow: FlowState, hasText: boolean): Status {
  if (flow === 'approved') return 'approved'
  if (flow === 'saved_unapproved') return 'needs_review'
  return hasText ? 'draft' : 'empty'
}

export function DemoPage() {
  const [flow, setFlow] = useState<FlowState>('idle')
  const [activeId, setActiveId] = useState('referral')
  const [texts, setTexts] = useState<Record<string, string>>({
    referral: 'The examinee was referred for an evaluation of attention and learning.',
    history: '',
    observations: '',
  })
  const [dirty, setDirty] = useState(false)
  const [checked, setChecked] = useState<Record<string, boolean>>({})
  const [selected, setSelected] = useState<string | null>(null)

  const text = texts[activeId] ?? ''
  const sections: RailSection[] = [
    { id: 'referral', title: TITLES['referral'] ?? '', status: activeStatus(flow, text.length > 0) },
    { id: 'history', title: TITLES['history'] ?? '', status: 'needs_review' },
    { id: 'observations', title: TITLES['observations'] ?? '', status: 'empty' },
  ]

  const setFlowState = (next: FlowState) => {
    setFlow(next)
    setDirty(next === 'sent_unsaved_draft')
  }
  const run = (action: FlowAction) => {
    switch (action) {
      case 'prepare_request':
        setFlowState('request_prepared')
        break
      case 'approve_request':
        setFlowState('request_approved')
        break
      case 'send_once':
        setTexts((t) => ({ ...t, [activeId]: `${t[activeId] ?? ''}\n\nGenerated draft paragraph.`.trim() }))
        setFlowState('sent_unsaved_draft')
        break
      case 'save_section':
        setFlowState('saved_unapproved')
        break
      case 'approve_section':
        setFlowState('approved')
        break
    }
  }
  const claims: ClaimRowData[] = CLAIMS.map((c) => ({ ...c, checked: checked[c.id] ?? false }))

  return (
    <div className="app-shell">
      <div className="shell-chrome">
        <div className="demo-label" data-testid="demo-label">
          <strong>Demo fixture</strong>
          <span>Synthetic content for component checks. Not part of the product.</span>
          <label>
            Flow state{' '}
            <select
              aria-label="Flow state (demo)"
              value={flow}
              onChange={(event) => {
                setFlowState(event.target.value as FlowState)
              }}
            >
              {FLOW_STATES.map((state) => (
                <option key={state} value={state}>
                  {state}
                </option>
              ))}
            </select>
          </label>
        </div>
        <PrivacyBanner />
      </div>
      <div className="report-grid">
        <SectionRail sections={sections} activeId={activeId} onSelect={setActiveId} />
        <main className="section-canvas" aria-label="Section editor" data-region="editor">
          <div className="reading-column">
            <SectionEditor
              title={TITLES[activeId] ?? ''}
              status={sections.find((s) => s.id === activeId)?.status ?? 'empty'}
              value={text}
              onChange={(value) => {
                setTexts((t) => ({ ...t, [activeId]: value }))
                setDirty(true)
                if (flow === 'saved_unapproved' || flow === 'approved') setFlow('sent_unsaved_draft')
              }}
              saved={!dirty}
              canSave={dirty}
              canApprove={flow === 'saved_unapproved' && !dirty}
              onSave={() => {
                run('save_section')
              }}
              onApprove={() => {
                run('approve_section')
              }}
              claims={claims}
              citations={[
                { id: 'cit-1', label: '[c-001]', sourceId: 'c-001' },
                { id: 'cit-2', label: '[c-002]', sourceId: 'c-002' },
              ]}
              selectedSourceId={selected}
              onToggleClaim={(id, value) => {
                setChecked((c) => ({ ...c, [id]: value }))
              }}
              onSelectSource={setSelected}
            />
            <PrimaryActionBar state={flow} onAction={run} />
          </div>
        </main>
        <SourceInspector
          source={selected ? (SOURCES[selected] ?? null) : null}
          casePanel={<p className="empty-hint">Case details slot (demo).</p>}
        />
      </div>
    </div>
  )
}
