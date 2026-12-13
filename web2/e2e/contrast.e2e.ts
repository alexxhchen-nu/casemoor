import { expect, test } from '@playwright/test'
import { auditContrast, auditFocusRings, auditHover, describe, summarize } from './contrast-audit'
import type { ContrastRow } from './contrast-audit'
import { driveFlow } from './helpers'

// Validates: Requirements 6.4, 6.5, 6.9
// WCAG 2.x contrast measured from computed styles on the real app, in every state of
// the main flow: text >= 4.5:1 (>= 3:1 large), and control borders, the current-item
// and selected-tab indicators and the focus ring >= 3:1. Zero failures is required;
// the numbers are printed so the report can quote them.
const describeOrDash = (row: ContrastRow | undefined): string => (row ? describe(row) : '-')

for (const [width, height] of [
  [1440, 900],
  [1024, 768],
] as const) {
  test(`contrast has 0 failures across the main flow at ${String(width)}x${String(height)}`, async ({ page }) => {
    test.setTimeout(180_000)
    await page.setViewportSize({ width, height })
    const rows: ContrastRow[] = []
    await driveFlow(page, async (state) => {
      rows.push(...(await auditContrast(page, state)))
      rows.push(...(await auditHover(page, state)))
      rows.push(...(await auditFocusRings(page, state)))
    })
    const { failures, min } = summarize(rows)
    const text = rows.filter((r) => r.kind.endsWith(':text') || r.kind.includes(':hover:text'))
    const lowest = (list: readonly ContrastRow[]): ContrastRow | undefined =>
      list.reduce<ContrastRow | undefined>((best, r) => (best === undefined || r.ratio < best.ratio ? r : best), undefined)
    const nonText = rows.filter((r) => !text.includes(r))
    console.log(
      `CONTRAST ${String(width)}x${String(height)}: ${String(rows.length)} measured, ${String(failures.length)} failures; ` +
        `lowest text: ${describeOrDash(lowest(text))}; lowest non-text: ${describeOrDash(lowest(nonText))}; ` +
        `closest to its floor: ${describeOrDash(min)}`,
    )
    expect(rows.length).toBeGreaterThan(100)
    expect(failures.map(describe)).toEqual([])
  })
}
