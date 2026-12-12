import { expect, test } from '@playwright/test'

test('placeholder page loads', async ({ page }) => {
  await page.goto('/')
  await expect(page.locator('#root')).toContainText('psychtool web2')
})
