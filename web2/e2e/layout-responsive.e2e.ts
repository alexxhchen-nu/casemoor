import { expect, test } from '@playwright/test'
import type { Locator, Page } from '@playwright/test'
import { VIEWPORTS, createCase, uniqueCaseId } from './helpers'

// Validates: Requirements 6.1, 6.2, 6.6
// DESIGN.md section 4: three columns above 1100px, and at <= 1024px the rail becomes a
// horizontal strip with the review column below the editor. Also the deterministic
// rail row: title column plus a right-aligned status column, never a second line.

interface Box {
  x: number
  y: number
  width: number
  height: number
}

async function box(locator: Locator): Promise<Box> {
  const b = await locator.boundingBox()
  if (!b) throw new Error('element has no box')
  return b
}

async function openCase(page: Page, width: number, height: number): Promise<void> {
  await page.setViewportSize({ width, height })
  await page.goto('/')
  await createCase(page, uniqueCaseId(`e2e-resp-${String(width)}`))
  await expect(page.locator('.rail-button')).toHaveCount(10)
}

test('1440x900 and 1280x800: three columns in one row, shell locked to the viewport', async ({ page }) => {
  for (const [width, height] of [
    [1440, 900],
    [1280, 800],
  ] as const) {
    await openCase(page, width, height)
    const rail = await box(page.locator('.section-rail'))
    const canvas = await box(page.locator('.section-canvas'))
    const inspector = await box(page.locator('.inspector'))
    expect(rail.width).toBeCloseTo(256, 0)
    expect(inspector.width).toBeCloseTo(360, 0)
    expect(canvas.x).toBeGreaterThanOrEqual(rail.x + rail.width - 1)
    expect(inspector.x).toBeGreaterThanOrEqual(canvas.x + canvas.width - 1)
    expect(Math.abs(rail.y - canvas.y)).toBeLessThan(1)
    expect(Math.abs(canvas.y - inspector.y)).toBeLessThan(1)
    // Shell locked: the page itself does not scroll; the regions do.
    expect(await page.evaluate(() => document.documentElement.scrollHeight <= window.innerHeight)).toBe(true)
  }
})

test('1024x768: rail is a horizontal strip above the editor, review column below it', async ({ page }) => {
  await openCase(page, 1024, 768)
  const rail = await box(page.locator('.section-rail'))
  const canvas = await box(page.locator('.section-canvas'))
  const inspector = await box(page.locator('.inspector'))
  // Stacked vertically, each full width.
  expect(canvas.y).toBeGreaterThanOrEqual(rail.y + rail.height - 1)
  expect(inspector.y).toBeGreaterThanOrEqual(canvas.y + canvas.height - 1)
  expect(canvas.width).toBeGreaterThan(900)
  expect(inspector.width).toBeGreaterThan(900)
  // The strip: one row, left to right, scroll-snap, entry widths within 148..210px.
  const list = page.locator('.rail-list')
  expect(await list.evaluate((el) => ({ display: getComputedStyle(el).display, snap: getComputedStyle(el).scrollSnapType }))).toEqual({
    display: 'flex',
    snap: 'x mandatory',
  })
  const entries = page.locator('.rail-entry')
  const boxes: Box[] = []
  for (let i = 0; i < (await entries.count()); i++) boxes.push(await box(entries.nth(i)))
  const firstBox = boxes.at(0)
  if (!firstBox) throw new Error('no rail entries')
  for (const b of boxes) {
    expect(Math.abs(b.y - firstBox.y)).toBeLessThan(1)
    expect(b.width).toBeGreaterThanOrEqual(147.5)
    expect(b.width).toBeLessThanOrEqual(210.5)
  }
  for (let i = 1; i < boxes.length; i++) {
    expect((boxes[i]?.x ?? 0) >= (boxes[i - 1]?.x ?? 0) + (boxes[i - 1]?.width ?? 0) - 1).toBe(true)
  }
  // The strip scrolls sideways, not the page.
  expect(await list.evaluate((el) => el.scrollWidth > el.clientWidth)).toBe(true)
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  // Natural page scroll below 1100px.
  expect(await page.evaluate(() => document.documentElement.scrollHeight > window.innerHeight)).toBe(true)
})

for (const { width, height } of VIEWPORTS) {
  test(`rail row is deterministic at ${String(width)}x${String(height)}: title wraps in its column, status tag right-aligned on its own column`, async ({ page }) => {
    await openCase(page, width, height)
    const buttons = page.locator('.rail-button')
    const count = await buttons.count()
    // The long template titles named in DESIGN review must be present, so the check below
    // covers them and not only short titles.
    const titles = await page.locator('.rail-title').allTextContents()
    expect(titles).toEqual(expect.arrayContaining(['Summary of Measures', 'Clinical Impressions', 'Reason for Referral']))
    // Stress every row: give each tag the widest label text ("Needs review"), as real data can.
    await page.locator('.rail-button .status-tag').evaluateAll((els) => {
      for (const el of els) el.lastChild?.replaceWith(document.createTextNode('Needs review'))
    })
    await expect(page.locator('.rail-button .status-tag').first()).toContainText('Needs review')
    const insets: number[] = []
    for (let i = 0; i < count; i++) {
      const button = buttons.nth(i)
      const b = await box(button)
      const title = await box(button.locator('.rail-title'))
      const tag = await box(button.locator('.status-tag'))
      // Own column: the tag starts after the title ends, so the title never sits under it.
      expect(tag.x, `title "${titles[i] ?? ''}"`).toBeGreaterThanOrEqual(title.x + title.width - 0.5)
      // Never on a second line: the tag stays inside the button, centred on the row.
      expect(tag.y).toBeGreaterThanOrEqual(b.y)
      expect(tag.y + tag.height).toBeLessThanOrEqual(b.y + b.height + 0.5)
      expect(Math.abs(tag.y + tag.height / 2 - (b.y + b.height / 2))).toBeLessThan(1.5)
      // The title wraps inside its column instead of overflowing it.
      expect(await button.locator('.rail-title').evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true)
      insets.push(b.x + b.width - (tag.x + tag.width))
    }
    // Same right inset on every row, whatever the title length or tag text.
    expect(Math.max(...insets) - Math.min(...insets)).toBeLessThan(1)
  })
}
