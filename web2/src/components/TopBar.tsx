import { useId } from 'react'

interface TopBarProps {
  caseIds?: readonly string[]
  caseId?: string | null
  onSelectCase?: (caseId: string) => void
  approved?: number
  total?: number
}

// Brand | case picker | approval summary. Create-case lives in the Case tab.
export function TopBar({ caseIds = [], caseId = null, onSelectCase, approved = 0, total = 0 }: TopBarProps) {
  const pickerId = useId()
  return (
    <header className="topbar">
      <div className="brand">
        psychtool
        <span className="brand-description">Source-first report drafting</span>
      </div>
      <span className="topbar-sep" aria-hidden="true" />
      <div className="topbar-case">
        <label className="field-label" htmlFor={pickerId}>
          Case
        </label>
        {caseIds.length === 0 ? (
          <span className="case-id" id={pickerId}>
            No case selected
          </span>
        ) : (
          <select
            id={pickerId}
            className="case-picker"
            value={caseId ?? ''}
            onChange={(event) => {
              onSelectCase?.(event.target.value)
            }}
          >
            {caseIds.map((id) => (
              <option key={id} value={id}>
                {id}
              </option>
            ))}
          </select>
        )}
      </div>
      <span className="topbar-sep" aria-hidden="true" />
      <div className="topbar-status" data-testid="topbar-approval">
        {String(approved)} of {String(total)} sections approved
      </div>
    </header>
  )
}
