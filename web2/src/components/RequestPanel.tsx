import { useEffect, useId, useRef } from 'react'
import type { EgressRequest } from '../api'
import { REQUEST_STATUS_TEXT, destinationText } from '../viewModel'

interface RequestPanelProps {
  request: EgressRequest | null
  sectionTitle: string
  // Shown for a request that is final: blocked, interrupted or sent.
  final: boolean
}

// The exact server preview: redacted content, destination, source versions and hash.
// The region is focusable so keyboard users can scroll it, and it takes focus when a
// new request appears so the review comes before approval.
export function RequestPanel({ request, sectionTitle, final }: RequestPanelProps) {
  const headingId = useId()
  const region = useRef<HTMLElement>(null)
  const requestId = request?.request_id ?? null
  useEffect(() => {
    if (requestId !== null) region.current?.focus()
  }, [requestId])
  if (request === null) {
    return (
      <section className="request-panel" aria-labelledby={headingId}>
        <h3 className="panel-heading" id={headingId}>
          Request
        </h3>
        <p className="empty-hint">No request prepared for this section. Prepare a request to review exactly what would be sent.</p>
      </section>
    )
  }
  return (
    <section
      ref={region}
      className="request-panel request-preview"
      aria-labelledby={headingId}
      role="region"
      tabIndex={0}
      data-testid="request-preview"
      data-request-status={request.status}
    >
      <h3 className="panel-heading" id={headingId}>
        Request for {sectionTitle}
      </h3>
      <p className="request-status" data-testid="request-status" data-final={final ? 'true' : 'false'}>
        {REQUEST_STATUS_TEXT[request.status]}
      </p>
      <dl className="request-meta">
        <dt>Destination</dt>
        <dd data-testid="request-destination">{destinationText(request)}</dd>
        {request.model !== '' ? (
          <>
            <dt>Model</dt>
            <dd>{request.model}</dd>
          </>
        ) : null}
        <dt>Source versions</dt>
        <dd>
          <ul className="request-sources" data-testid="request-sources">
            {request.source_refs.map((ref) => (
              <li key={ref.id}>
                {ref.id} <span className="muted">v{String(ref.version)}</span>
              </li>
            ))}
          </ul>
        </dd>
        {request.identifier_categories.length > 0 ? (
          <>
            <dt>Masked identifiers</dt>
            <dd>{request.identifier_categories.join(', ')}</dd>
          </>
        ) : null}
        <dt>Content hash</dt>
        <dd className="request-hash" data-testid="request-hash">
          {request.content_hash}
        </dd>
      </dl>
      <h4 className="panel-subheading">Exact content to be sent (identifiers masked)</h4>
      <pre className="request-content" data-testid="request-content">
        {request.preview}
      </pre>
    </section>
  )
}
