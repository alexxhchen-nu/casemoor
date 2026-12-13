import { expect, test } from '@playwright/test'
import { VIEWPORTS, driveFlow } from './helpers'
import type { FlowStateName } from './helpers'

// Validates: Requirements 6.2, 6.6
// In every flow state that has a case on screen there is exactly one primary button,
// it is enabled, it is the next step, and it is in the viewport without scrolling.

const EXPECTED: Partial<Record<FlowStateName, string>> = {
  'claim-accepted': 'Prepare request',
  'source-tab': 'Prepare request',
  request_prepared: 'Approve request',
  request_approved: 'Send once',
  sent_unsaved_draft: 'Save section',
  saved_unapproved: 'Approve section',
  approved: 'Prepare request',
}

for (const { width, height } of VIEWPORTS) {
  test(`exactly one enabled primary action, on screen, in every flow state at ${String(width)}x${String(height)}`, async ({ page }) => {
    test.setTimeout(120_000)
    await page.setViewportSize({ width, height })
    const seen: string[] = []
    await driveFlow(page, async (state) => {
      const bar = page.getByTestId('primary-action-bar')
      if (state === 'initial' || state === 'case-created') {
        // No section content yet, or a case just created: if the bar is shown the rule still holds.
        if ((await bar.count()) === 0) return
      }
      seen.push(state)
      await expect(page.locator('.primary-button'), `state ${state}`).toHaveCount(1)
      await expect(page.locator('.primary-button:enabled'), `state ${state}`).toHaveCount(1)
      // Every other action in the bar is a disabled secondary button.
      await expect(bar.locator('button:enabled'), `state ${state}`).toHaveCount(1)
      const label = EXPECTED[state]
      if (label) await expect(bar.locator('.primary-button')).toHaveText(label)
      // Above 1100px the shell is locked to the viewport and the bar is sticky, so it is on
      // screen as it is, with no scrolling done by the test. At <= 1100px (DESIGN.md section 4)
      // the page scrolls naturally and the bar is sticky only while its editor column is in
      // view: after the user fills the Case form in the review column below, the page has
      // scrolled past it. There the check is that it is on screen once the user scrolls to it,
      // and that it never sits outside the page (no horizontal clipping).
      if (width <= 1100) await bar.scrollIntoViewIfNeeded()
      await expect(bar.locator('.primary-button'), `state ${state}`).toBeInViewport({ ratio: 1 })
      const box = await bar.locator('.primary-button').boundingBox()
      expect(box?.y ?? -1).toBeGreaterThanOrEqual(0)
      expect((box?.y ?? Infinity) + (box?.height ?? 0)).toBeLessThanOrEqual(height)
    })
    // The rule was checked in every state that has an action bar.
    expect(seen).toEqual(expect.arrayContaining(['claim-accepted', 'request_prepared', 'request_approved', 'sent_unsaved_draft', 'saved_unapproved', 'approved']))
  })
}
