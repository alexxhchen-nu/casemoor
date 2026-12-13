import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { acceptFirstCandidate, createCase, pasteMaterial, uniqueCaseId } from './helpers'
// Validates: Requirements 6.1, 6.2, 6.6
// Screenshot diff at 1440x900, 1280x800 and 1024x768 against stored baselines, with
// variable copy (case id, editor text, claim and source text, notes) masked. The pass
// number is the share of differing pixels over the whole viewport. Agreed threshold: 2%
// (same method and number as web/e2e/visual.e2e.ts and web/tests/visual-threshold.test.ts).
//
// Honesty note: the baselines in e2e/baselines/ were generated from the current web2
// build, keyed by platform: e2e/baselines/<process.platform>/ (win32 was generated on
// Windows with system Chrome; linux has none yet). They are a regression guard only: they
// catch later layout, token or component changes. They are NOT independent evidence that
// the screen matches DESIGN.md or the prototype. Font rendering differs per OS, so a
// platform never compares against another platform's images. On a platform without
// baselines the test FAILS (it never passes silently); create them there with
// PSYCHTOOL_UPDATE_BASELINES=1, review the images, then commit them.
const HERE = dirname(fileURLToPath(import.meta.url))
const BASELINES = resolve(HERE, 'baselines', process.platform)
const UPDATE = process.env['PSYCHTOOL_UPDATE_BASELINES'] === '1'
const THRESHOLD = 0.02
// Per-channel tolerance for anti-aliasing noise, as in the web/ test.
const CHANNEL_TOLERANCE = 16
const VIEWPORTS = [
  { name: '1440x900', width: 1440, height: 900 },
  { name: '1280x800', width: 1280, height: 800 },
  { name: '1024x768', width: 1024, height: 768 },
] as const
// Variable copy is masked by making its text transparent, not with Playwright's `mask`
// overlay: the overlay paints above everything, so at 1024x768 it also hid the sticky
// primary action bar that sits over the editor. Boxes, borders and layout still render.
const MASK_CSS = `
  .case-picker, .case-id, .editor-text, .claim-row, .claim-row *, .source-card, .source-card *, .note, .note * {
    color: transparent !important;
    -webkit-text-fill-color: transparent !important;
    text-shadow: none !important;
  }
`
async function diffRatio(page: Page, current: Buffer, baseline: Buffer): Promise<{ ratio: number; width: number; height: number }> {
  return page.evaluate(
    async ([a64, b64, tolerance]) => {
      const load = (b: string): Promise<HTMLImageElement> =>
        new Promise((ok, fail) => {
          const img = new Image()
          img.onload = () => {
            ok(img)
          }
          img.onerror = () => {
            fail(new Error('png load failed'))
          }
          img.src = 'data:image/png;base64,' + b
        })
      const [a, b] = await Promise.all([load(a64), load(b64)])
      // A size change is a full mismatch, not a partial compare.
      if (a.width !== b.width || a.height !== b.height) return { ratio: 1, width: a.width, height: a.height }
      const canvas = document.createElement('canvas')
      canvas.width = a.width
      canvas.height = a.height
      const ctx = canvas.getContext('2d')
      if (!ctx) throw new Error('no 2d context')
      const read = (img: HTMLImageElement): Uint8ClampedArray => {
        ctx.clearRect(0, 0, a.width, a.height)
        ctx.drawImage(img, 0, 0)
        return ctx.getImageData(0, 0, a.width, a.height).data
      }
      const x = read(a)
      const y = read(b)
      let differing = 0
      for (let i = 0; i < x.length; i += 4) {
        if (
          Math.abs((x[i] ?? 0) - (y[i] ?? 0)) > tolerance ||
          Math.abs((x[i + 1] ?? 0) - (y[i + 1] ?? 0)) > tolerance ||
          Math.abs((x[i + 2] ?? 0) - (y[i + 2] ?? 0)) > tolerance
        ) {
          differing += 1
        }
      }
      return { ratio: differing / (a.width * a.height), width: a.width, height: a.height }
    },
    [current.toString('base64'), baseline.toString('base64'), CHANNEL_TOLERANCE] as const,
  )
}
for (const viewport of VIEWPORTS) {
  test(`screenshot diff vs baseline is under 2% at ${viewport.name} (variable copy masked)`, async ({ page }) => {
    test.setTimeout(90_000)
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await page.setViewportSize({ width: viewport.width, height: viewport.height })
    await page.goto('/')
    // Same fixed state every run: a case with one accepted claim, its source open.
    await createCase(page, uniqueCaseId(`e2e-vis-${viewport.name}`))
    await pasteMaterial(page, 'vis-material')
    await page.getByRole('button', { name: /^History/ }).click()
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('History')
    await acceptFirstCandidate(page)
    await page.locator('.claim-row').first().locator('.claim-source').click()
    await expect(page.getByTestId('source-card')).toBeVisible()
    await page.evaluate(async () => {
      await document.fonts.ready
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
      for (const el of document.querySelectorAll('.section-rail, .section-canvas, .inspector, .rail-list')) {
        el.scrollTop = 0
        el.scrollLeft = 0
      }
      window.scrollTo(0, 0)
    })
    await page.mouse.move(0, 0)
    const shot = await page.screenshot({
      fullPage: false,
      animations: 'disabled',
      caret: 'hide',
      style: MASK_CSS,
    })
    mkdirSync(BASELINES, { recursive: true })
    const file = resolve(BASELINES, `web2-${viewport.name}.png`)
    if (UPDATE) {
      writeFileSync(file, shot)
      console.log(`SCREENSHOT ${viewport.name}: baseline written to ${file}`)
    }
    expect(
      existsSync(file),
      `no ${process.platform} baseline at ${file}. Create it with PSYCHTOOL_UPDATE_BASELINES=1 ` +
        `(in CI: run the ci workflow manually with update_baselines=true and download the ` +
        `web2-visual-baselines artifact), review the images, then commit them.`,
    ).toBe(true)
    const diff = await diffRatio(page, shot, readFileSync(file))
    console.log(
      `SCREENSHOT ${viewport.name}: ${(diff.ratio * 100).toFixed(2)}% differing pixels ` +
        `(${String(diff.width)}x${String(diff.height)}, threshold ${String(THRESHOLD * 100)}%)`,
    )
    expect(diff.ratio, `viewport ${viewport.name}: ${(diff.ratio * 100).toFixed(2)}% exceeds 2%`).toBeLessThanOrEqual(THRESHOLD)
  })
}
