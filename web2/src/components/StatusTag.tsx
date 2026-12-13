// Status = color + glyph + text label, never color alone (DESIGN.md section 1).
export type Status = 'empty' | 'draft' | 'needs_review' | 'approved'

export const STATUS_META: Readonly<Record<Status, { glyph: string; label: string }>> = {
  empty: { glyph: '○', label: 'Empty' },
  draft: { glyph: '!', label: 'Draft' },
  needs_review: { glyph: '?', label: 'Needs review' },
  approved: { glyph: '✓', label: 'Approved' },
}

export function StatusTag({ status }: { status: Status }) {
  const meta = STATUS_META[status]
  return (
    <span className={`status-tag status-tag--${status}`} data-status={status}>
      <span className="status-glyph" aria-hidden="true">
        {meta.glyph}
      </span>
      {meta.label}
    </span>
  )
}
