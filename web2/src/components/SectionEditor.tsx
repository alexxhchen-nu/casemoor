import { useId } from 'react'
import { StatusTag } from './StatusTag'
import type { Status } from './StatusTag'

export interface ClaimRowData {
  id: string
  text: string
  status: Status
  checked: boolean
}

export interface CitationData {
  id: string
  label: string
  sourceId: string
}

interface SectionEditorProps {
  title: string
  value: string
  onChange: (value: string) => void
  saved: boolean
  canSave: boolean
  canApprove: boolean
  onSave: () => void
  onApprove: () => void
  claims: readonly ClaimRowData[]
  citations?: readonly CitationData[]
  selectedSourceId?: string | null
  onToggleClaim: (id: string, checked: boolean) => void
  // Source-first: selecting only reports the id. The editor stays mounted and editable.
  onSelectSource: (sourceId: string) => void
}

export function SectionEditor({
  title,
  value,
  onChange,
  saved,
  canSave,
  canApprove,
  onSave,
  onApprove,
  claims,
  citations = [],
  selectedSourceId = null,
  onToggleClaim,
  onSelectSource,
}: SectionEditorProps) {
  const titleId = useId()
  return (
    <section className="section-editor" data-testid="section-editor" aria-labelledby={titleId}>
      <h1 className="section-title" id={titleId}>
        {title}
      </h1>
      <div className="editor-toolbar" role="toolbar" aria-label="Section actions">
        <button type="button" className="secondary-button" disabled={!canSave} onClick={onSave}>
          Save section
        </button>
        <button type="button" className="secondary-button" disabled={!canApprove} onClick={onApprove}>
          Approve section
        </button>
        <span className="save-state" role="status" data-saved={saved ? 'true' : 'false'}>
          <span aria-hidden="true">{saved ? '✓' : '•'}</span> {saved ? 'Saved' : 'Unsaved changes'}
        </span>
      </div>
      <textarea
        className="editor-text"
        aria-labelledby={titleId}
        value={value}
        rows={12}
        onChange={(event) => {
          onChange(event.target.value)
        }}
      />
      {citations.length > 0 && (
        <p className="citation-list" aria-label="Citations">
          {citations.map((citation) => (
            <button
              key={citation.id}
              type="button"
              className="citation-button"
              aria-pressed={selectedSourceId === citation.sourceId}
              onClick={() => {
                onSelectSource(citation.sourceId)
              }}
            >
              {citation.label}
            </button>
          ))}
        </p>
      )}
      <h2 className="claims-heading">Claims</h2>
      {claims.length === 0 ? (
        <p className="empty-hint">No claims yet for this section.</p>
      ) : (
        <ul className="claim-list">
          {claims.map((claim) => (
            <li key={claim.id} className="claim-row" data-claim-id={claim.id}>
              <input
                type="checkbox"
                className="claim-check"
                aria-label={`Include claim ${claim.id}`}
                checked={claim.checked}
                onChange={(event) => {
                  onToggleClaim(claim.id, event.target.checked)
                }}
              />
              <div className="claim-body">
                <button
                  type="button"
                  className="claim-source"
                  aria-pressed={selectedSourceId === claim.id}
                  onClick={() => {
                    onSelectSource(claim.id)
                  }}
                >
                  {claim.text}
                </button>
                <div className="claim-meta">
                  <StatusTag status={claim.status} />
                  <span className="claim-id">{claim.id}</span>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
