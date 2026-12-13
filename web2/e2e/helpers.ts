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

export function uniqueCaseId(prefix: string): string {
  return `${prefix}-${String(Date.now())}`
}
