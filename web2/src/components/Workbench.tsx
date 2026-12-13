import { useEffect, useId } from 'react'
import { OFFLINE_MESSAGE } from '../copy'
import { useWorkbench } from '../useWorkbench'
import { CasePanel, NoteLine } from './CasePanel'
import { PrimaryActionBar } from './PrimaryActionBar'
import { SectionEditor } from './SectionEditor'
import { SectionRail } from './SectionRail'
import { ShellLayout } from './ShellLayout'
import { SourceInspector } from './SourceInspector'
import { TopBar } from './TopBar'

// The wired product screen: real data from the local server.
export function Workbench() {
  const wb = useWorkbench()
  const reviewerId = useId()
  const { reviewerAsk } = wb
  useEffect(() => {
    if (reviewerAsk > 0) document.getElementById(reviewerId)?.focus()
  }, [reviewerAsk, reviewerId])
  const flowNeedsReviewer = wb.flow === 'request_prepared' || (wb.flow === 'saved_unapproved' && wb.licensedGate)
  const editor = !wb.hasCase ? (
    <section className="empty-state" aria-label="No case selected">
      <h1 className="section-title">{wb.loading ? 'Loading' : 'No case yet'}</h1>
      <p className="prose">
        {wb.loading
          ? 'Loading cases from the local server.'
          : 'Create a case, then add synthetic or public material to start drafting.'}
      </p>
      {wb.loading ? null : (
        <button
          type="button"
          className="secondary-button"
          onClick={() => {
            wb.setTab('case')
          }}
        >
          Open the Case tab
        </button>
      )}
      <NoteLine note={wb.notes.case} />
    </section>
  ) : (
    <>
      {wb.online ? null : <NoteLine note={{ kind: 'error', text: OFFLINE_MESSAGE }} />}
      <SectionEditor
        title={wb.activeTitle}
        status={wb.status}
        value={wb.text}
        onChange={wb.edit}
        saved={!wb.dirty}
        canSave={wb.dirty && !wb.busy}
        canApprove={!wb.dirty && !wb.busy && wb.status !== 'approved' && wb.status !== 'empty'}
        onSave={() => {
          void wb.saveActive()
        }}
        onApprove={() => {
          void wb.approveActive()
        }}
        claims={wb.claimRows}
        selectedSourceId={wb.selectedClaimId}
        onToggleClaim={wb.toggleClaim}
        onSelectSource={wb.selectSource}
        onSetClaimVerification={(id, value) => {
          void wb.setVerification(id, value)
        }}
      />
      <PrimaryActionBar state={wb.flow} onAction={wb.run}>
        <div className="reviewer-row">
          <label htmlFor={reviewerId}>
            Reviewer name{flowNeedsReviewer ? ' (required)' : ''}
          </label>
          <input
            id={reviewerId}
            value={wb.reviewer}
            aria-invalid={wb.reviewerMissing && wb.reviewer.trim() === ''}
            autoComplete="off"
            onChange={(event) => {
              wb.setReviewer(event.target.value)
            }}
          />
        </div>
        <NoteLine note={wb.notes.request} />
        <NoteLine note={wb.notes.section} />
      </PrimaryActionBar>
    </>
  )
  return (
    <ShellLayout
      topBar={
        <TopBar
          caseIds={wb.caseIds}
          caseId={wb.caseId}
          onSelectCase={wb.selectCase}
          approved={wb.approved}
          total={wb.rail.length}
        />
      }
      rail={
        <SectionRail
          sections={wb.rail}
          activeId={wb.activeId ?? ''}
          onSelect={wb.selectSection}
        />
      }
      editor={editor}
      inspector={
        <SourceInspector
          source={wb.source}
          tab={wb.tab}
          onTabChange={wb.setTab}
          emptyHint={
            wb.sourceUnavailable
              ? 'The source passage is not available: this material has a newer version than the claim.'
              : undefined
          }
          casePanel={<CasePanel wb={wb} />}
        />
      }
    />
  )
}
