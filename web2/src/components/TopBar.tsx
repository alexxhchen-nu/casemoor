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
        <svg
          className="brand-mark"
          width="24"
          height="24"
          viewBox="0 0 24 24"
          aria-hidden="true"
        >
          <rect x="1" y="1" width="22" height="22" rx="6" className="brand-mark-bg" />
          <path
            d="M7.25 10.75a4.75 4.75 0 0 1 9.5 0v5.15a1.6 1.6 0 0 1-1.6 1.6h-6.3a1.6 1.6 0 0 1-1.6-1.6v-5.15Z"
            className="brand-mark-stroke"
          />
          <path
            d="M7.25 14.35c1.65-.95 3.1-.95 4.75 0s3.1.95 4.75 0"
            className="brand-mark-stroke"
          />
        </svg>
        Casemoor
        <span className="brand-description">Calm, source-traceable clinical synthesis</span>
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
