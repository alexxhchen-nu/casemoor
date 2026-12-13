import { expect, test } from 'bun:test'
import { renderToStaticMarkup } from 'react-dom/server'
import { App } from './App'
import { PRIVACY_NOTICE } from './components/PrivacyBanner'

// Validates: Requirements 6.1, 6.4, 6.5, 6.7, 6.8, 6.9, 6.10, 6.14
const html = renderToStaticMarkup(<App />)

test('renders the three regions: section rail, editor, inspector', () => {
  expect(html).toContain('data-region="rail"')
  expect(html).toContain('data-region="editor"')
  expect(html).toContain('data-region="inspector"')
  expect(html).toContain('<main ')
})

test('inspector has Source and Case tabs with Source selected', () => {
  expect(html).toMatch(/role="tab"[^>]*aria-selected="true"[^>]*>Source</)
  expect(html).toMatch(/role="tab"[^>]*aria-selected="false"[^>]*>Case</)
})

test('privacy banner sits above the scrollable report grid, never inside it', () => {
  const banner = html.indexOf('data-testid="privacy-banner"')
  const grid = html.indexOf('class="report-grid"')
  const main = html.indexOf('<main ')
  expect(banner).toBeGreaterThan(-1)
  expect(banner).toBeLessThan(grid)
  expect(banner).toBeLessThan(main)
  // Nothing after the grid opens may contain the banner or its text.
  expect(html.slice(grid)).not.toContain(PRIVACY_NOTICE)
  expect(html.slice(grid)).not.toContain('privacy-banner')
})

test('privacy notice states development status and makes no compliance claim', () => {
  expect(html).toContain(PRIVACY_NOTICE)
  expect(html).not.toMatch(/hipaa[- ]compliant|compliant with hipaa/i)
})

test('no element or text mentions Export', () => {
  expect(html).not.toMatch(/export/i)
})
