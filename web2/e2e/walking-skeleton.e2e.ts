import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import { acceptFirstCandidate, createCase, openCaseTab, pasteMaterial, uniqueCaseId } from './helpers'

// Validates: Requirements 6.2, 6.6, 4.3
// Walking skeleton against the REAL new server (fake profile, temp database):
// create case -> paste synthetic text with confirmation -> accept a claim -> prepare ->
// approve -> send -> unsaved draft -> save -> approve section -> reload keeps the text.

const bar = (page: Page) => page.getByTestId('primary-action-bar')

async function expectOnePrimary(page: Page, label: string): Promise<void> {
  await expect(page.locator('.primary-button:enabled')).toHaveCount(1)
  await expect(page.locator('.primary-button')).toHaveCount(1)
  await expect(bar(page).locator('.primary-button:enabled')).toHaveText(label)
  // The single primary action is always on screen, with no scrolling.
  await expect(bar(page)).toBeInViewport({ ratio: 1 })
}

test('walking skeleton: case, paste, claim, prepare, approve, send, save, approve, reload', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/')
  await expect(page).toHaveTitle('psychtool')
  await expect(page.getByTestId('privacy-banner')).toBeVisible()

  const caseId = uniqueCaseId('e2e')
  await createCase(page, caseId)
  await pasteMaterial(page, 'e2e-material')

  // Claims are accepted for the section that is open: History.
  await page.getByRole('button', { name: /^History/ }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('History')
  await acceptFirstCandidate(page)
  const row = page.locator('.claim-row').first()
  await expect(row.getByLabel(/Include claim/)).toBeChecked()

  // Claim status: pending -> verified.
  const verification = row.getByLabel(/Status of claim/)
  await expect(verification).toHaveValue('pending')
  await verification.selectOption('verified')
  await expect(verification).toHaveValue('verified')

  // Source tab shows the real passage; the editor stays mounted and editable.
  const editor = page.getByTestId('section-editor').locator('textarea')
  await editor.evaluate((el: { setAttribute: (n: string, v: string) => void }) => {
    el.setAttribute('data-probe', '1')
  })
  await row.locator('.claim-source').click()
  await expect(page.getByRole('tab', { name: 'Source' })).toHaveAttribute('aria-selected', 'true')
  const card = page.getByTestId('source-card')
  await expect(card).toContainText('Synthetic practice note')
  await expect(card).toContainText('E2E synthetic note')
  await expect(page.getByTestId('source-location')).toHaveText('Paragraph 1')
  await expect(card).not.toContainText(/page/i)
  await expect(editor).toHaveAttribute('data-probe', '1')
  await expect(editor).toBeEditable()

  // 1. Prepare.
  await expectOnePrimary(page, 'Prepare request')
  await bar(page).getByRole('button', { name: 'Prepare request' }).click()
  const preview = page.getByTestId('request-preview')
  await expect(preview).toBeVisible()
  await expect(preview).toBeFocused()
  await expect(page.getByTestId('request-status')).toContainText('Prepared')
  await expect(page.getByTestId('request-content')).toContainText('Synthetic practice note')
  await expect(page.getByTestId('request-destination')).toContainText('None. Offline test transport')
  await expect(page.getByTestId('request-sources')).toContainText('e2e-material-v1-p001')
  await expect(page.getByTestId('request-hash')).toHaveText(/^[0-9a-f]{64}$/)
  await expectOnePrimary(page, 'Approve request')
  await expect(bar(page)).toContainText('Approving this request only allows sending it. It is not clinical approval.')

  // 2. Approve: needs a reviewer, and never sends.
  await bar(page).getByRole('button', { name: 'Approve request' }).click()
  await expect(page.getByRole('alert')).toContainText('Enter the reviewer name')
  await expect(page.getByLabel(/Reviewer name/)).toBeFocused()
  await expect(page.getByTestId('request-status')).toContainText('Prepared')
  await page.getByLabel(/Reviewer name/).fill('Reviewer A')
  await bar(page).getByRole('button', { name: 'Approve request' }).click()
  await expect(page.getByTestId('request-status')).toContainText('Approved. Not sent yet.')
  await expect(editor).toHaveValue('')
  await expectOnePrimary(page, 'Send once')

  // 3. Send once: the text lands as an unsaved draft.
  await bar(page).getByRole('button', { name: 'Send once' }).click()
  await expect(editor).toHaveValue(/FAKE OFFLINE RESPONSE/)
  await expect(page.getByTestId('save-state')).toHaveText(/Unsaved changes/)
  await expect(page.getByTestId('request-status')).toContainText('Sent. This request cannot be sent again.')
  await expect(page.getByRole('button', { name: 'Send once' })).toBeDisabled()
  await expect(page.getByRole('button', { name: 'Approve section' }).first()).toBeDisabled()
  await expectOnePrimary(page, 'Save section')
  await expect(page.getByTestId('section-editor').locator('.status-tag')).toHaveText(/Draft/)

  // 4. Save, then approve the section.
  await bar(page).getByRole('button', { name: 'Save section' }).click()
  await expect(page.getByTestId('save-state')).toHaveText(/Saved/)
  await expect(page.getByTestId('section-editor').locator('.status-tag')).toHaveText(/Draft/)
  await expectOnePrimary(page, 'Approve section')
  await bar(page).getByRole('button', { name: 'Approve section' }).click()
  await expect(page.getByTestId('section-editor').locator('.status-tag')).toHaveText(/Approved/)
  await expect(page.getByTestId('approval-count')).toHaveText('1 of 10 approved')
  await expect(page.locator('.rail-button[aria-current="true"] .status-tag')).toHaveText(/Approved/)

  // 5. An edit after approval clears the approval until saved.
  await editor.click()
  await page.keyboard.press('Control+End')
  await page.keyboard.type(' Extra.')
  await expect(page.getByTestId('section-editor').locator('.status-tag')).toHaveText(/Draft/)
  await expect(page.getByTestId('approval-count')).toHaveText('0 of 10 approved')
  await expectOnePrimary(page, 'Save section')
  await expect(page.getByRole('button', { name: 'Approve section' }).first()).toBeDisabled()

  // 6. Reload: the saved (approved) text is on the server; the unsaved edit is gone.
  await page.reload()
  const picker = page.getByRole('combobox', { name: 'Case', exact: true })
  await expect(picker).toBeVisible()
  if ((await picker.inputValue()) !== caseId) await picker.selectOption(caseId)
  await expect(picker).toHaveValue(caseId)
  await page.getByRole('button', { name: /^History/ }).click()
  await expect(page.getByTestId('section-editor').locator('textarea')).toHaveValue(/^FAKE OFFLINE RESPONSE.*saving\.$/)
  await expect(page.getByTestId('section-editor').locator('.status-tag')).toHaveText(/Approved/)
  await expect(page.locator('.claim-row')).toHaveCount(1)
  await expect(page.getByText(/export/i)).toHaveCount(0)
})

test('upload accepts .md; a scanned PDF shows the fixed type-only message', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/')
  await createCase(page, uniqueCaseId('e2e-up'))
  await openCaseTab(page)
  await page.getByRole('button', { name: 'Upload .txt or .md' }).click()
  const fill = async (id: string) => {
    await page.getByLabel('Material ID (anonymous slug)').fill(id)
    await page.getByLabel('Title', { exact: true }).fill('Upload note')
    await page.getByLabel('Provider', { exact: true }).fill('synthetic author')
    await page.getByLabel('Date', { exact: true }).fill('2026-11-21')
  }
  // Without the per-case confirmation nothing is sent.
  await fill('up-1')
  await page.getByLabel(/File \(/).setInputFiles({
    name: 'scan.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('SECRET-FILE-CONTENT'),
  })
  await page.getByRole('button', { name: 'Upload material' }).click()
  await expect(page.getByRole('alert')).toContainText('Confirm that this case contains synthetic material only.')
  await page.getByLabel('This case contains only synthetic or public material').check()
  await page.getByRole('button', { name: 'Upload material' }).click()
  const alert = page.getByRole('alert')
  await expect(alert).toContainText('Scanned PDFs and images are not supported in this version')
  await expect(alert).not.toContainText('SECRET-FILE-CONTENT')

  // The per-case confirmation is now recorded, so the checkbox is gone.
  await expect(page.getByLabel('This case contains only synthetic or public material')).toHaveCount(0)
  await expect(page.getByText('Synthetic-only confirmation recorded for this case.')).toBeVisible()
  await fill('up-2')
  await page.getByLabel(/File \(/).setInputFiles({
    name: 'note.md',
    mimeType: 'text/markdown',
    buffer: Buffer.from('# Synthetic note\n\nSynthetic markdown paragraph about reading.\n'),
  })
  await page.getByRole('button', { name: 'Upload material' }).click()
  await expect(page.getByText(/Material up-2 saved with/)).toBeVisible()
})

test('a send that cannot complete offers no resend', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/')
  await createCase(page, uniqueCaseId('e2e-unc'))
  await pasteMaterial(page, 'unc-material')
  await page.getByRole('button', { name: /^History/ }).click()
  await acceptFirstCandidate(page)
  await bar(page).getByRole('button', { name: 'Prepare request' }).click()
  await page.getByLabel(/Reviewer name/).fill('Reviewer A')
  await bar(page).getByRole('button', { name: 'Approve request' }).click()
  await expect(page.getByTestId('request-status')).toContainText('Approved. Not sent yet.')
  // The connection drops on the send call: the outcome is uncertain.
  await page.route('**/egress/*/send', (route) => route.abort('connectionreset'))
  await bar(page).getByRole('button', { name: 'Send once' }).click()
  await expect(page.getByRole('alert')).toContainText('uncertain')
  await expect(page.getByRole('alert')).toContainText('cannot be sent again')
  await expect(page.getByTestId('request-status')).toContainText('cannot be sent again')
  await expect(page.getByRole('button', { name: 'Send once' })).toBeDisabled()
  await expect(page.getByRole('button', { name: /resend|retry/i })).toHaveCount(0)
  // No text was added to the section.
  await expect(page.getByTestId('section-editor').locator('textarea')).toHaveValue('')
  await expect(page.locator('.primary-button:enabled')).toHaveCount(1)
})
