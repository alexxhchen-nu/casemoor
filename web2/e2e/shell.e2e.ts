import { expect, test } from '@playwright/test'

// Validates: Requirements 6.1, 6.4, 6.5, 6.7, 6.8, 6.9, 6.10, 6.14
for (const [width, height] of [
  [1440, 900],
  [1280, 800],
] as const) {
  test(`three regions are visible side by side at ${String(width)}x${String(height)}`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await page.goto('/')
    const rail = page.locator('[data-region="rail"]')
    const editor = page.locator('[data-region="editor"]')
    const inspector = page.locator('[data-region="inspector"]')
    await expect(rail).toBeVisible()
    await expect(editor).toBeVisible()
    await expect(inspector).toBeVisible()
    const [r, e, i] = await Promise.all([rail.boundingBox(), editor.boundingBox(), inspector.boundingBox()])
    expect(r?.width).toBe(256)
    expect((r?.x ?? 0) + (r?.width ?? 0)).toBeLessThanOrEqual(e?.x ?? 0)
    expect((e?.x ?? 0) + (e?.width ?? 0)).toBeLessThanOrEqual(i?.x ?? 0)
    const topbar = await page.locator('.topbar').boundingBox()
    expect(topbar?.height).toBe(56)
  })
}

test('privacy banner stays visible after scrolling the editor', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/')
  const banner = page.getByTestId('privacy-banner')
  await expect(banner).toContainText('Not approved for real patient data')
  await page.locator('[data-region="editor"]').evaluate((el: { scrollTop: number; scrollHeight: number }) => {
    el.scrollTop = el.scrollHeight
  })
  await expect(banner).toBeInViewport({ ratio: 1 })
})

test('privacy banner stays visible after scrolling the page on a narrow viewport', async ({ page }) => {
  await page.setViewportSize({ width: 1000, height: 600 })
  await page.goto('/')
  await page.evaluate('window.scrollTo(0, document.body.scrollHeight)')
  expect(await page.evaluate<number>('window.scrollY')).toBeGreaterThan(0)
  await expect(page.getByTestId('privacy-banner')).toBeInViewport({ ratio: 1 })
})

test('no Export entry anywhere', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByText(/export/i)).toHaveCount(0)
  await expect(page.getByRole('button', { name: /export/i })).toHaveCount(0)
  await expect(page.getByRole('link', { name: /export/i })).toHaveCount(0)
})

test('inspector tabs switch by keyboard', async ({ page }) => {
  await page.goto('/')
  const source = page.getByRole('tab', { name: 'Source' })
  const caseTab = page.getByRole('tab', { name: 'Case' })
  await expect(source).toHaveAttribute('aria-selected', 'true')
  await source.focus()
  await page.keyboard.press('ArrowRight')
  await expect(caseTab).toHaveAttribute('aria-selected', 'true')
  await expect(caseTab).toBeFocused()
  await expect(page.getByRole('tabpanel')).toContainText('Case details')
  await page.keyboard.press('ArrowLeft')
  await expect(source).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByRole('tabpanel')).toContainText('source passage')
})

test('focus ring is 2px accent-ink with 3px offset', async ({ page }) => {
  await page.goto('/')
  await page.keyboard.press('Tab')
  const focused = page.locator(':focus')
  await expect(focused).toHaveCSS('outline-width', '2px')
  await expect(focused).toHaveCSS('outline-offset', '3px')
  await expect(focused).toHaveCSS('outline-style', 'solid')
})
