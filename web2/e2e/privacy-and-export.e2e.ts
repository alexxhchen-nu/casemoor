import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import { VIEWPORTS, driveFlow, createCase, uniqueCaseId } from './helpers'

// Validates: Requirements 6.1, 6.12
// The privacy banner stays on screen outside every scroll area; there is no Export
// control, text, link or menu item anywhere; no HIPAA-compliance claim is made.

const BANNER = 'Development build. Synthetic or public materials only. Not approved for real patient data.'

// The banner is a decorative "i" glyph (aria-hidden) plus the notice. The notice text
// must match exactly, and the banner must contain nothing else.
async function expectBannerText(page: Page): Promise<void> {
  const banner = page.getByTestId('privacy-banner')
  await expect(banner.locator('.privacy-banner-glyph')).toHaveAttribute('aria-hidden', 'true')
  await expect(banner.locator('span:not(.privacy-banner-glyph)')).toHaveText(BANNER)
  await expect(banner).toHaveText(`i${BANNER}`)
}
async function scrollEverything(page: Page): Promise<void> {
  await page.evaluate(() => {
    for (const el of document.querySelectorAll('*')) {
      if (el.scrollHeight > el.clientHeight + 1 && getComputedStyle(el).overflowY !== 'visible') el.scrollTop = el.scrollHeight
    }
    window.scrollTo(0, document.documentElement.scrollHeight)
  })
  await page.mouse.move(400, 400)
  await page.mouse.wheel(0, 4000)
  await page.waitForTimeout(100)
}

for (const { width, height } of VIEWPORTS) {
  test(`privacy banner stays visible outside the scroll area at ${String(width)}x${String(height)}`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await page.goto('/')
    await createCase(page, uniqueCaseId(`e2e-priv-${String(width)}`))
    const banner = page.getByTestId('privacy-banner')
    await expectBannerText(page)
    await expect(banner).toBeInViewport({ ratio: 1 })

    // Long editor text and a long page, then scroll the editor, the regions and the page.
    await page.getByRole('button', { name: /^History/ }).click()
    const editor = page.getByTestId('section-editor').locator('textarea')
    await editor.fill(Array.from({ length: 120 }, (_, i) => `Synthetic line ${String(i + 1)}.`).join('\n'))
    await scrollEverything(page)
    await editor.press('Control+End')
    await scrollEverything(page)

    // Still fully on screen, directly under the top bar.
    await expect(banner).toBeInViewport({ ratio: 1 })
    const box = await banner.boundingBox()
    const bar = await page.locator('.topbar').boundingBox()
    expect(box).not.toBeNull()
    expect(Math.abs((box?.y ?? 0) - ((bar?.y ?? 0) + (bar?.height ?? 0)))).toBeLessThan(1.5)
    expect(box?.y ?? -1).toBeLessThan(120)
    // The page really did scroll (or the regions did), so the check above is not vacuous.
    const scrolled = await page.evaluate(() => {
      const moved = [...document.querySelectorAll('.section-canvas, .section-rail, .inspector')].some((e) => e.scrollTop > 0)
      return moved || window.scrollY > 0
    })
    expect(scrolled).toBe(true)

    // Not inside any scrolling region, and no ancestor of the banner clips or scrolls it away.
    const placement = await page.evaluate(() => {
      const el = document.querySelector('[data-testid="privacy-banner"]')
      const inRegion = el?.closest('.section-canvas, .section-rail, .inspector, .report-grid') !== null
      let position = ''
      for (let p: Element | null = el?.parentElement ?? null; p; p = p.parentElement) {
        const pos = getComputedStyle(p).position
        if (pos === 'sticky' || pos === 'fixed') {
          position = pos
          break
        }
      }
      return { inRegion, position }
    })
    expect(placement.inRegion).toBe(false)
    expect(['sticky', 'fixed']).toContain(placement.position)
  })
}

// Text, attribute and accessible-name scan of the whole DOM in every flow state.
async function exportMentions(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const re = /export/i
    const found: string[] = []
    for (const el of document.querySelectorAll('*')) {
      for (const attr of ['aria-label', 'title', 'href', 'name', 'value', 'alt', 'placeholder', 'download', 'data-testid', 'id', 'class', 'data-action']) {
        const v = el.getAttribute(attr)
        if (v !== null && re.test(v)) found.push(`${el.tagName}[${attr}]=${v}`)
      }
      for (const n of el.childNodes) {
        if (n.nodeType === Node.TEXT_NODE && re.test(n.textContent ?? '')) found.push(`${el.tagName} text`)
      }
      if ((el instanceof HTMLTextAreaElement || el instanceof HTMLInputElement) && re.test(el.value)) found.push(`${el.tagName} value`)
    }
    if (re.test(document.title)) found.push('title')
    return found
  })
}

test('no Export control, text, link, menu item or download anywhere in any flow state', async ({ page }) => {
  test.setTimeout(120_000)
  await page.setViewportSize({ width: 1440, height: 900 })
  let states = 0
  await driveFlow(page, async (state) => {
    states += 1
    expect(await exportMentions(page), `state ${state}`).toEqual([])
    await expect(page.getByText(/export/i)).toHaveCount(0)
    await expect(page.getByRole('button', { name: /export/i })).toHaveCount(0)
    await expect(page.getByRole('link', { name: /export/i })).toHaveCount(0)
    await expect(page.getByRole('menuitem', { name: /export/i })).toHaveCount(0)
    await expect(page.locator('a[download], [download]')).toHaveCount(0)
    // No menu of any kind exists to hide one in.
    await expect(page.getByRole('menu')).toHaveCount(0)
  })
  expect(states).toBe(9)
})

test('no HIPAA-compliance claim in any flow state; the banner says what the build is not approved for', async ({ page }) => {
  test.setTimeout(120_000)
  await page.setViewportSize({ width: 1440, height: 900 })
  const claim =
    /hipaa[\s-]*(compliant|compliance|certified|ready|approved|secure|safe|protected)|(complian\w+|certif\w+|approv\w+)\s+(with|under|for)\s+hipaa|hipaa[\s-]*covered/i
  await driveFlow(page, async (state) => {
    const text = await page.evaluate(() => document.body.innerText + '\n' + document.title)
    expect(text, `state ${state}`).not.toMatch(claim)
    await expectBannerText(page)
  })
})
