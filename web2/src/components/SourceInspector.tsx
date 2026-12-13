import { useState } from 'react'
import type { ReactNode } from 'react'
import { InspectorTabs } from './InspectorTabs'
import type { InspectorTabId } from './InspectorTabs'

// Every part except `id` and `passage` is optional and omitted when missing.
// `location` is shown verbatim; page numbers are never composed here.
export interface SourceCardData {
  id: string
  material?: string
  version?: string
  location?: string
  passage: string
  highlight?: string
}

export function SourceCard({ source }: { source: SourceCardData }) {
  const { material, version, location, passage, highlight } = source
  const at = highlight ? passage.indexOf(highlight) : -1
  return (
    <article className="source-card" data-testid="source-card">
      {location ? (
        <p className="source-location" data-testid="source-location">
          {location}
        </p>
      ) : null}
      {material || version ? (
        <dl className="source-meta">
          {material ? (
            <>
              <dt>Material</dt>
              <dd>{material}</dd>
            </>
          ) : null}
          {version ? (
            <>
              <dt>Version</dt>
              <dd>{version}</dd>
            </>
          ) : null}
        </dl>
      ) : null}
      <blockquote className="source-passage">
        {at >= 0 && highlight ? (
          <>
            {passage.slice(0, at)}
            <mark>{highlight}</mark>
            {passage.slice(at + highlight.length)}
          </>
        ) : (
          passage
        )}
      </blockquote>
    </article>
  )
}

interface SourceInspectorProps {
  source: SourceCardData | null
  casePanel?: ReactNode
}

export function SourceInspector({ source, casePanel }: SourceInspectorProps) {
  const [tab, setTab] = useState<InspectorTabId>('source')
  const [seen, setSeen] = useState<string | null>(source?.id ?? null)
  // A newly selected source brings the Source tab forward.
  const currentId = source?.id ?? null
  if (currentId !== seen) {
    setSeen(currentId)
    if (currentId !== null) setTab('source')
  }
  return (
    <aside className="inspector" aria-label="Inspector" data-region="inspector">
      <InspectorTabs
        active={tab}
        onActiveChange={setTab}
        sourcePanel={
          source ? (
            <SourceCard source={source} />
          ) : (
            <p className="empty-hint">Select a claim or citation to see its source passage here.</p>
          )
        }
        casePanel={casePanel}
      />
    </aside>
  )
}
