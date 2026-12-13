// Static top bar (task 9.1): brand | case | status. Placeholder values only;
// data wiring is task 9.3.
export function TopBar() {
  return (
    <header className="topbar">
      <div className="brand">
        psychtool
        <span className="brand-description">Source-first report drafting</span>
      </div>
      <span className="topbar-sep" aria-hidden="true" />
      <div className="topbar-case">
        <span className="field-label">Case</span>
        <span className="case-id">No case selected</span>
      </div>
      <span className="topbar-sep" aria-hidden="true" />
      <div className="topbar-status">
        <span className="status-tag">
          <span className="status-glyph" aria-hidden="true">
            !
          </span>
          Draft · 0 of 4 approved
        </span>
      </div>
    </header>
  )
}
