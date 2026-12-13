import { expect, test } from '@playwright/test'
import { OFFLINE_MESSAGE, SAVE_FAILURE_MESSAGE, SERVICE_NOT_RUNNING_MESSAGE } from '../src/copy'
import { createCase, pasteMaterial, uniqueCaseId } from './helpers'

// ADR 0023: fixed copy for service-not-running, offline and save failure. Failures are
// simulated with page.route abort; synthetic data only.

test('service not running: plain-language message when the server cannot be reached at startup', async ({ page }) => {
  await page.route('**/api/templates', (route) => route.abort())
  await page.route('**/api/workspaces', (route) => route.abort())
  await page.goto('/')
  await expect(page.getByRole('alert').filter({ hasText: SERVICE_NOT_RUNNING_MESSAGE })).toBeVisible()
})

test('offline: a lost connection while calling the server shows the offline copy', async ({ page }) => {
  await page.goto('/')
  await createCase(page, uniqueCaseId('e2e-offline'))
  await pasteMaterial(page, 'offline-material')
  await page.route('**/api/workspaces/**/suggestions**', (route) => route.abort())
  await page.getByRole('button', { name: 'Find candidate claims' }).click()
  await expect(page.getByRole('alert').filter({ hasText: OFFLINE_MESSAGE })).toBeVisible()
})

test('save failure: the fixed copy appears and the editor text stays', async ({ page }) => {
  await page.goto('/')
  await createCase(page, uniqueCaseId('e2e-save-fail'))
  // The case data finishes loading after the case is selected; wait so it cannot reset the draft.
  await expect(page.getByText(/Case .* created/)).toBeVisible()
  const marker = 'Synthetic save-failure preservation sentence about a timed reading exercise.'
  const editor = page.getByTestId('section-editor').locator('textarea')
  await editor.fill(marker)
  await expect(page.getByTestId('save-state')).toHaveText(/Unsaved changes/)
  await page.route('**/api/workspaces/**/sections/**', (route) => {
    if (route.request().method() === 'PUT') return route.abort()
    return route.continue()
  })
  await page.getByTestId('section-editor').getByRole('button', { name: 'Save section' }).click()
  await expect(page.getByRole('alert').filter({ hasText: SAVE_FAILURE_MESSAGE })).toBeVisible()
  await expect(editor).toHaveValue(marker)
  await expect(page.getByTestId('save-state')).toHaveText(/Unsaved changes/)
})
