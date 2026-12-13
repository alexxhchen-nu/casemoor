import { expect } from '@playwright/test'
import type { Page } from '@playwright/test'

// Synthetic text only. Two paragraphs, so two candidate claims.
export const SYNTHETIC_TEXT =
  'Synthetic practice note: the fictional student completed a timed reading exercise.\n\n' +
  'Synthetic follow-up: the fictional student described the exercise as easy.'

export const CONFIRM_LABEL = 'This case contains only synthetic or public material'

export async function openCaseTab(page: Page): Promise<void> {
  const tab = page.getByRole('tab', { name: 'Case' })
  if ((await tab.getAttribute('aria-selected')) !== 'true') await tab.click()
  await expect(tab).toHaveAttribute('aria-selected', 'true')
}

export async function createCase(page: Page, caseId: string): Promise<void> {
  await openCaseTab(page)
  await page.getByLabel('New case ID').fill(caseId)
  await page.getByRole('button', { name: 'Create case' }).click()
  await expect(page.getByRole('combobox', { name: 'Case', exact: true })).toHaveValue(caseId)
}

export async function fillMaterialFields(page: Page, materialId: string): Promise<void> {
  await page.getByLabel('Material ID (anonymous slug)').fill(materialId)
  await page.getByLabel('Title', { exact: true }).fill('E2E synthetic note')
  await page.getByLabel('Provider', { exact: true }).fill('synthetic author')
  await page.getByLabel('Date', { exact: true }).fill('2026-11-20')
}

export async function pasteMaterial(page: Page, materialId: string): Promise<void> {
  await openCaseTab(page)
  await fillMaterialFields(page, materialId)
  await page.getByLabel('Synthetic text').fill(SYNTHETIC_TEXT)
  await page.getByLabel(CONFIRM_LABEL).check()
  await page.getByRole('button', { name: 'Save pasted material' }).click()
  await expect(page.getByText(/Material .* saved with 2 paragraphs/)).toBeVisible()
}

export async function acceptFirstCandidate(page: Page): Promise<void> {
  await openCaseTab(page)
  await page.getByRole('button', { name: 'Find candidate claims' }).click()
  const candidates = page.getByRole('list', { name: 'Candidate claims' })
  await expect(candidates).toBeVisible()
  await candidates.getByRole('button', { name: 'Accept claim' }).first().click()
  await expect(page.locator('.claim-row')).toHaveCount(1)
}

export const FLOW_STATE_NAMES = [
  'initial',
  'case-created',
  'claim-accepted',
  'source-tab',
  'request_prepared',
  'request_approved',
  'sent_unsaved_draft',
  'saved_unapproved',
  'approved',
] as const
export type FlowStateName = (typeof FLOW_STATE_NAMES)[number]

// Walks the real main flow once and calls `visit` in every state. The viewport is
// whatever the caller set. Synthetic text only.
export async function driveFlow(page: Page, visit: (state: FlowStateName) => Promise<void>): Promise<void> {
  const bar = page.getByTestId('primary-action-bar')
  await page.goto('/')
  await expect(page.getByTestId('privacy-banner')).toBeVisible()
  await visit('initial')

  await createCase(page, uniqueCaseId('e2e-flow'))
  await visit('case-created')

  await pasteMaterial(page, 'flow-material')
  await page.getByRole('button', { name: /^History/ }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('History')
  await acceptFirstCandidate(page)
  await visit('claim-accepted')

  await page.locator('.claim-row').first().locator('.claim-source').click()
  await expect(page.getByTestId('source-card')).toBeVisible()
  await visit('source-tab')

  await bar.getByRole('button', { name: 'Prepare request' }).click()
  await expect(page.getByTestId('request-status')).toContainText('Prepared')
  await visit('request_prepared')

  await page.getByLabel(/Reviewer name/).fill('Reviewer A')
  await bar.getByRole('button', { name: 'Approve request' }).click()
  await expect(page.getByTestId('request-status')).toContainText('Approved. Not sent yet.')
  await visit('request_approved')

  await bar.getByRole('button', { name: 'Send once' }).click()
  await expect(page.getByTestId('save-state')).toHaveText(/Unsaved changes/)
  await visit('sent_unsaved_draft')

  await bar.getByRole('button', { name: 'Save section' }).click()
  await expect(page.getByTestId('save-state')).toHaveText(/Saved/)
  await visit('saved_unapproved')

  await bar.getByRole('button', { name: 'Approve section' }).click()
  await expect(page.getByTestId('section-editor').locator('.status-tag')).toHaveText(/Approved/)
  await visit('approved')
}

export const VIEWPORTS = [
  { width: 1440, height: 900 },
  { width: 1280, height: 800 },
  { width: 1024, height: 768 },
] as const

export function uniqueCaseId(prefix: string): string {
  return `${prefix}-${String(Date.now())}`
}
