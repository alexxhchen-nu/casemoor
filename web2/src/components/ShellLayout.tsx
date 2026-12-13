import { InspectorTabs } from './InspectorTabs'
import { PrivacyBanner } from './PrivacyBanner'
import { TopBar } from './TopBar'

// Static shell (task 9.1). Real SectionRail / SectionEditor / Source panels
// replace the placeholders in 9.2. There is deliberately no Export entry.
const PLACEHOLDER_SECTIONS = [
  'Reason for referral',
  'Background history',
  'Behavioral observations',
  'Test results',
] as const

export function ShellLayout() {
  return (
    <div className="app-shell">
      <div className="shell-chrome">
        <TopBar />
        <PrivacyBanner />
      </div>
      <div className="report-grid">
        <nav className="section-rail" aria-label="Report sections" data-region="rail">
          <h2 className="rail-heading">Sections</h2>
          <ol className="rail-list">
            {PLACEHOLDER_SECTIONS.map((name, index) => (
              <li key={name} className="rail-item" aria-current={index === 0 ? 'true' : undefined}>
                <span className="rail-glyph" aria-hidden="true">
                  ○
                </span>
                <span>{name}</span>
                <span className="placeholder-note">Empty</span>
              </li>
            ))}
          </ol>
        </nav>
        <main className="section-canvas" aria-label="Section editor" data-region="editor">
          <div className="reading-column">
            <h1 className="section-title">Reason for referral</h1>
            <p className="placeholder-note">Placeholder content. The editor arrives in a later task.</p>
            {Array.from({ length: 8 }, (_, i) => (
              <p key={i} className="prose">
                Placeholder paragraph. Draft text for this section will be written and reviewed here,
                with each statement linked to its source material.
              </p>
            ))}
          </div>
        </main>
        <aside className="inspector" aria-label="Inspector" data-region="inspector">
          <InspectorTabs />
        </aside>
      </div>
    </div>
  )
}
