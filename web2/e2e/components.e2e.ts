import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'

// Validates: Requirements 6.2, 6.3, 6.6
// Runs against /demo.html, a labelled component fixture (synthetic content).

const STATES = [
  'idle',
  'request_prepared',
  'request_approved',
  'sent_unsaved_draft',
  'saved_unapproved',
  'approved',
] as const

async function open(page: Page) {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/demo.html')
  await expect(page.getByTestId('demo-label')).toContainText('Demo fixture')
}

test('every status tag shows a glyph and a text label, not color alone', async ({ page }) => {
  await open(page)
  const tags = page.locator('.status-tag')
  const count = await tags.count()
  expect(count).toBeGreaterThan(3)
  const pairs: Record<string, string> = { Empty: '○', Draft: '!', 'Needs review': '?', Approved: '✓' }
  for (let i = 0; i < count; i++) {
    const tag = tags.nth(i)
    const text = ((await tag.textContent()) ?? '').trim()
    const label = Object.keys(pairs).find((l) => text.endsWith(l))
    expect(label, `tag text: ${text}`).toBeDefined()
    expect(text.startsWith(pairs[label ?? ''] ?? '?')).toBe(true)
    await expect(tag.locator('.status-glyph')).toHaveAttribute('aria-hidden', 'true')
  }
})

test('section rail moves focus with arrow keys and keeps one tab stop', async ({ page }) => {
  await open(page)
  const items = page.locator('.rail-button')
  await expect(items).toHaveCount(3)
  await expect(items.nth(0)).toHaveAttribute('tabindex', '0')
  await expect(items.nth(1)).toHaveAttribute('tabindex', '-1')
  await items.nth(0).focus()
  await page.keyboard.press('ArrowDown')
  await expect(items.nth(1)).toBeFocused()
  await expect(items.nth(1)).toHaveAttribute('tabindex', '0')
  await expect(items.nth(0)).toHaveAttribute('tabindex', '-1')
  await page.keyboard.press('End')
  await expect(items.nth(2)).toBeFocused()
  await page.keyboard.press('ArrowDown')
  await expect(items.nth(0)).toBeFocused()
  await page.keyboard.press('ArrowUp')
  await expect(items.nth(2)).toBeFocused()
  // Moving focus does not select; Enter does.
  await expect(items.nth(0)).toHaveAttribute('aria-current', 'true')
  await page.keyboard.press('Enter')
  await expect(items.nth(2)).toHaveAttribute('aria-current', 'true')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Behavioral observations')
})

test('clicking a claim or citation shows the source and keeps the editor editable', async ({ page }) => {
  await open(page)
  const editor = page.getByTestId('section-editor')
  const text = editor.locator('textarea')
  await text.click()
  await page.keyboard.press('Control+End')
  await page.keyboard.type(' First.')
  await editor.locator('.claim-source', { hasText: 'Homework takes' }).click()
  await expect(page.getByTestId('source-card')).toContainText('Parent interview')
  await expect(page.getByTestId('source-location')).toHaveText('Paragraph 3')
  await expect(page.locator('.source-passage mark')).toHaveText('homework takes about two hours')
  await expect(editor).toBeVisible()
  await expect(text).toBeEnabled()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await text.click()
  await page.keyboard.press('Control+End')
  await page.keyboard.type(' Second.')
  await expect(text).toHaveValue(/First\. Second\.$/)
  await expect(editor.locator('.save-state')).toContainText('Unsaved changes')

  // A citation also selects a source and keeps the same textarea mounted.
  // Probe attribute survives only if the same DOM node stays mounted.
  await text.evaluate((el: { setAttribute: (name: string, value: string) => void }) => {
    el.setAttribute('data-probe', '1')
  })
  await editor.getByRole('button', { name: '[c-002]' }).click()
  await expect(page.getByTestId('source-card')).toContainText('School report')
  await expect(page.getByTestId('source-location')).toHaveCount(0)
  await expect(text).toHaveAttribute('data-probe', '1')
  await text.click()
  await page.keyboard.press('Control+End')
  await page.keyboard.type(' Third.')
  await expect(text).toHaveValue(/Third\.$/)
})

test('exactly one enabled primary button in every flow state', async ({ page }) => {
  await open(page)
  const select = page.getByLabel('Flow state (demo)')
  const bar = page.getByTestId('primary-action-bar')
  const labels: Record<string, string> = {
    idle: 'Prepare request',
    request_prepared: 'Approve request',
    request_approved: 'Send once',
    sent_unsaved_draft: 'Save section',
    saved_unapproved: 'Approve section',
    approved: 'Prepare request',
  }
  for (const state of STATES) {
    await select.selectOption(state)
    await expect(page.locator('.primary-button:enabled')).toHaveCount(1)
    await expect(bar.locator('.primary-button:enabled')).toHaveText(labels[state] ?? '')
    await expect(page.locator('.primary-button')).toHaveCount(1)
  }
  await select.selectOption('request_prepared')
  await expect(bar).toContainText('It is not clinical approval.')
})

test('walking the flow with the primary button reaches approved', async ({ page }) => {
  await open(page)
  const bar = page.getByTestId('primary-action-bar')
  for (let step = 0; step < 5; step++) {
    await bar.locator('.primary-button:enabled').click()
  }
  await expect(bar).toHaveAttribute('data-flow-state', 'approved')
  await expect(page.getByTestId('approval-count')).toContainText('1 of 3 approved')
  await expect(page.locator('.save-state')).toContainText('Saved')
})

test('component demo has no Export entry', async ({ page }) => {
  await open(page)
  await expect(page.getByText(/export/i)).toHaveCount(0)
})
