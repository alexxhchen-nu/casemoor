import { expect, test } from '@playwright/test'
import type { Locator, Page } from '@playwright/test'
import { CONFIRM_LABEL, SYNTHETIC_TEXT, createCase, uniqueCaseId } from './helpers'

// The segmented date field follows the browser locale (mm/dd/yyyy in en-US, yyyy/mm/dd
// in zh-CN), so the typed keys only mean what the test says in en-US.
test.use({ locale: 'en-US', launchOptions: { args: ['--lang=en-US'] } })

// Validates: Requirements 6.9, 6.10
// The whole main flow with the keyboard only (no pointer): create case, add material,
// pick a section from the rail, find and accept a claim, then Prepare, Approve, Send,
// Save and Approve section. Every stop shows the focus ring from DESIGN.md section 6:
// 2px solid accent-ink with a 3px offset.

const ACCENT_INK = 'rgb(196, 42, 0)'

// Presses Tab until `target` has focus. Fails if it is not reached, so a control
// that cannot be reached by keyboard is a test failure, not a hang.
async function tabTo(page: Page, target: Locator, max = 120): Promise<void> {
  await expect(target).toBeVisible()
  const handle = await target.elementHandle()
  for (let i = 0; i < max; i++) {
    const focused = await page.evaluate((el) => el === document.activeElement, handle)
    if (focused) {
      await expectFocusRing(page)
      return
    }
    await page.keyboard.press('Tab')
  }
  throw new Error(`not reached by Tab within ${String(max)} presses`)
}

async function expectFocusRing(page: Page): Promise<void> {
  const ring = await page.evaluate(() => {
    const el = document.activeElement
    if (!el || el === document.body) return null
    const cs = getComputedStyle(el)
    const box = el.getBoundingClientRect()
    // Horizontal clipping check: the ring (2px + 3px offset) must fit in the nearest
    // ancestor that clips horizontally, or it is cut off on screen.
    let clip = { left: 0, right: window.innerWidth }
    for (let p = el.parentElement; p; p = p.parentElement) {
      const o = getComputedStyle(p).overflowX
      if (o !== 'visible') {
        const r = p.getBoundingClientRect()
        clip = { left: r.left, right: r.right }
        break
      }
    }
    return {
      style: cs.outlineStyle,
      width: cs.outlineWidth,
      offset: cs.outlineOffset,
      color: cs.outlineColor,
      roomLeft: box.left - clip.left,
      roomRight: clip.right - box.right,
    }
  })
  expect(ring).not.toBeNull()
  expect(ring).toMatchObject({ style: 'solid', width: '2px', offset: '3px', color: ACCENT_INK })
  expect(ring?.roomLeft ?? 0).toBeGreaterThanOrEqual(5)
  expect(ring?.roomRight ?? 0).toBeGreaterThanOrEqual(5)
}

async function activeText(page: Page): Promise<string> {
  return page.evaluate(() => (document.activeElement as HTMLElement | null)?.innerText.replace(/\s+/g, ' ').trim() ?? '')
}

async function type(page: Page, target: Locator, text: string): Promise<void> {
  await tabTo(page, target)
  await page.keyboard.type(text)
}

test('main flow completes with the keyboard only, with the focus ring on every stop', async ({ page }) => {
  test.setTimeout(120_000)
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/')
  await expect(page.getByTestId('privacy-banner')).toBeVisible()
  const caseId = uniqueCaseId('e2e-kbd')

  // Inspector tabs: arrow keys move and activate; one tab stop.
  const source = page.getByRole('tab', { name: 'Source' })
  const caseTab = page.getByRole('tab', { name: 'Case' })
  await tabTo(page, source)
  await expect(caseTab).toHaveAttribute('tabindex', '-1')
  await page.keyboard.press('ArrowRight')
  await expect(caseTab).toHaveAttribute('aria-selected', 'true')
  await expect(caseTab).toBeFocused()
  await page.keyboard.press('ArrowRight')
  await expect(source).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('End')
  await expect(caseTab).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('Home')
  await expect(source).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('ArrowLeft')
  await expect(caseTab).toHaveAttribute('aria-selected', 'true')
  await expectFocusRing(page)

  // Create case: Enter submits the form.
  await type(page, page.getByLabel('New case ID'), caseId)
  await page.keyboard.press('Enter')
  await expect(page.getByRole('combobox', { name: 'Case', exact: true })).toHaveValue(caseId)

  // Add pasted material. Date is typed into the segmented field (mm/dd/yyyy).
  await type(page, page.getByLabel('Material ID (anonymous slug)'), 'kbd-material')
  await type(page, page.getByLabel('Title', { exact: true }), 'Keyboard synthetic note')
  await type(page, page.getByLabel('Provider', { exact: true }), 'synthetic author')
  await tabTo(page, page.getByLabel('Date', { exact: true }))
  await page.keyboard.type('11202026')
  await expect(page.getByLabel('Date', { exact: true })).toHaveValue('2026-11-20')
  await type(page, page.getByLabel('Synthetic text'), SYNTHETIC_TEXT)
  await tabTo(page, page.getByLabel(CONFIRM_LABEL))
  await page.keyboard.press('Space')
  await expect(page.getByLabel(CONFIRM_LABEL)).toBeChecked()
  await tabTo(page, page.getByRole('button', { name: 'Save pasted material' }))
  await page.keyboard.press('Enter')
  await expect(page.getByText(/Material .* saved with 2 paragraphs/)).toBeVisible()

  // Section rail: one tab stop; arrows move focus only, Enter selects.
  const rail = page.locator('.rail-button')
  expect(await rail.evaluateAll((els) => els.filter((e) => e.getAttribute('tabindex') === '0').length)).toBe(1)
  const count = await rail.count()
  // Compare by section id: the button's text is title + tag, and innerText (grid gap
  // becomes a newline) differs from the textContent that toHaveText reads.
  const currentBefore = await page.locator('.rail-button[aria-current="true"]').getAttribute('data-section-id')
  expect(currentBefore).not.toBeNull()
  await tabTo(page, page.locator('.rail-button[tabindex="0"]'))
  const first = await activeText(page)
  await page.keyboard.press('Home')
  const home = await activeText(page)
  await page.keyboard.press('ArrowDown')
  const second = await activeText(page)
  expect(second).not.toBe(home)
  await page.keyboard.press('ArrowUp')
  expect(await activeText(page)).toBe(home)
  await page.keyboard.press('ArrowUp')
  const last = await activeText(page)
  await page.keyboard.press('End')
  expect(await activeText(page)).toBe(last)
  await page.keyboard.press('ArrowDown')
  expect(await activeText(page)).toBe(home)
  expect(first.length).toBeGreaterThan(0)
  expect(count).toBeGreaterThan(2)
  // Moving focus did not change the open section.
  await expect(page.locator('.rail-button[aria-current="true"]')).toHaveAttribute('data-section-id', currentBefore ?? '')
  // Walk to History and open it with Enter.
  await page.keyboard.press('Home')
  for (let i = 0; i < count && !(await activeText(page)).startsWith('History'); i++) await page.keyboard.press('ArrowDown')
  expect(await activeText(page)).toMatch(/^History/)
  await expectFocusRing(page)
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('History')

  // Claims: find candidates, accept one.
  await tabTo(page, page.getByRole('button', { name: 'Find candidate claims' }))
  await page.keyboard.press('Enter')
  await tabTo(page, page.getByRole('list', { name: 'Candidate claims' }).getByRole('button', { name: 'Accept claim' }).first())
  await page.keyboard.press('Enter')
  await expect(page.locator('.claim-row')).toHaveCount(1)

  // The single primary action walks the request flow.
  const bar = page.getByTestId('primary-action-bar')
  const press = async (name: string): Promise<void> => {
    await tabTo(page, bar.getByRole('button', { name }))
    await page.keyboard.press('Enter')
  }
  await press('Prepare request')
  await expect(page.getByTestId('request-status')).toContainText('Prepared')
  await type(page, page.getByLabel(/Reviewer name/), 'Reviewer A')
  await press('Approve request')
  await expect(page.getByTestId('request-status')).toContainText('Approved. Not sent yet.')
  await press('Send once')
  await expect(page.getByTestId('save-state')).toHaveText(/Unsaved changes/)
  await press('Save section')
  await expect(page.getByTestId('save-state')).toHaveText(/Saved/)
  await press('Approve section')
  await expect(page.getByTestId('section-editor').locator('.status-tag')).toHaveText(/Approved/)
  await expect(page.getByTestId('approval-count')).toHaveText('1 of 10 approved')
})

test('focus ring is drawn on every Tab stop of the empty and loaded app at 1024x768', async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 768 })
  await page.goto('/')
  // Without a case the only tab stop is the inspector tab list, so create one first.
  await createCase(page, uniqueCaseId('e2e-kbd-ring'))
  await page.evaluate(() => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
  })
  const seen = new Set<string>()
  for (let i = 0; i < 60; i++) {
    await page.keyboard.press('Tab')
    const id = await page.evaluate(() => {
      const el = document.activeElement
      if (!el || el === document.body) return null
      return `${el.tagName}|${(el.textContent ?? '').slice(0, 30)}|${el.getAttribute('aria-label') ?? ''}|${el.id}`
    })
    if (id === null) continue
    if (seen.has(id)) break
    seen.add(id)
    // In the horizontal rail strip the ring must still fit inside the scroll container.
    await expectFocusRing(page)
  }
  expect(seen.size).toBeGreaterThan(5)
})
