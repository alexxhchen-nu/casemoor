// Persistent privacy strip. Rendered outside the scrollable regions and never
// claims compliance (AGENTS.md; DESIGN.md section 6).
export const PRIVACY_NOTICE =
  'Development build. Synthetic or public materials only. Not approved for real patient data.'

export function PrivacyBanner() {
  return (
    <section className="privacy-banner" aria-label="Privacy notice" data-testid="privacy-banner">
      <span className="privacy-banner-glyph" aria-hidden="true">
        i
      </span>
      <span>{PRIVACY_NOTICE}</span>
    </section>
  )
}
