import type { ReactNode } from 'react'
import { PrivacyBanner } from './PrivacyBanner'

// Three-region shell: top bar and privacy banner stay put; rail, editor and inspector
// scroll on their own. There is deliberately no Export entry.
interface ShellLayoutProps {
  topBar: ReactNode
  rail: ReactNode
  editor: ReactNode
  inspector: ReactNode
}

export function ShellLayout({ topBar, rail, editor, inspector }: ShellLayoutProps) {
  return (
    <div className="app-shell">
      <div className="shell-chrome">
        {topBar}
        <PrivacyBanner />
      </div>
      <div className="report-grid">
        {rail}
        <main className="section-canvas" aria-label="Section editor" data-region="editor">
          <div className="reading-column">{editor}</div>
        </main>
        {inspector}
      </div>
    </div>
  )
}
