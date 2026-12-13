import { expect, test } from '@playwright/test'
import { acceptFirstCandidate, createCase, pasteMaterial, uniqueCaseId } from './helpers'

// Validates: Requirements 6.2, 6.6
// Layout rules found in the preview review, checked on the wired app at both sizes.
for (const [width, height] of [
  [1440, 900],
  [1280, 800],
] as const) {
  test(`sticky primary action, inline status, bounded text area at ${String(width)}x${String(height)}`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await page.goto('/')
    await createCase(page, uniqueCaseId(`e2e-lay-${String(width)}`))
    await pasteMaterial(page, 'lay-material')
    await page.getByRole('button', { name: /^History/ }).click()
    await acceptFirstCandidate(page)

    const bar = page.getByTestId('primary-action-bar')
    const area = page.getByTestId('section-editor').locator('textarea')
    const claims = page.getByRole('heading', { name: 'Claims' })

    // (1) The single primary action is on screen without scrolling, and only one is enabled.
    await expect(bar).toBeInViewport({ ratio: 1 })
    await expect(page.locator('.primary-button:enabled')).toHaveCount(1)
    await expect(page.locator('.primary-button')).toHaveCount(1)

    // (3) The text area defaults to about 12 lines, so the claims are in the first screen.
    const empty = await area.boundingBox()
    expect(empty?.height ?? 0).toBeGreaterThan(250)
    expect(empty?.height ?? 0).toBeLessThan(400)
    await expect(claims).toBeInViewport({ ratio: 1 })
    await expect(page.locator('.claim-row').first()).toBeInViewport({ ratio: 1 })
    // The first claim is not hidden behind the sticky bar.
    const firstRow = await page.locator('.claim-row').first().boundingBox()
    const barBox = await bar.boundingBox()
    expect((firstRow?.y ?? 0) + (firstRow?.height ?? 0)).toBeLessThanOrEqual((barBox?.y ?? 0) + 1)

    // It grows with the text, up to a maximum, and the bar stays on screen.
    await area.fill(Array.from({ length: 80 }, (_, i) => `Synthetic line ${String(i + 1)}.`).join('\n'))
    const grown = await area.boundingBox()
    expect(grown?.height ?? 0).toBeGreaterThan(empty?.height ?? 0)
    expect(grown?.height ?? 0).toBeLessThanOrEqual(Math.max(480, height / 2) + 2)
    await expect(bar).toBeInViewport({ ratio: 1 })
    await expect(page.locator('.primary-button:enabled')).toHaveCount(1)
    await expect(bar.locator('.primary-button:enabled')).toHaveText('Save section')

    // (2) Status tags sit inline with their titles in the rail and in the editor heading.
    const railButton = page.locator('.rail-button[aria-current="true"]')
    const railTitle = await railButton.locator('.rail-title').boundingBox()
    const railTag = await railButton.locator('.status-tag').boundingBox()
    expect(Math.abs((railTitle?.y ?? 0) + (railTitle?.height ?? 0) / 2 - ((railTag?.y ?? 0) + (railTag?.height ?? 0) / 2))).toBeLessThan(6)
    const title = await page.locator('.section-heading .section-title').boundingBox()
    const tag = await page.locator('.section-heading .status-tag').boundingBox()
    expect(Math.abs((title?.y ?? 0) + (title?.height ?? 0) / 2 - ((tag?.y ?? 0) + (tag?.height ?? 0) / 2))).toBeLessThan(20)
    // Same StatusTag markup in both places: glyph + label.
    await expect(railButton.locator('.status-tag')).toHaveText(/Draft/)
    await expect(page.locator('.section-heading .status-tag')).toHaveText(/Draft/)
  })
}
