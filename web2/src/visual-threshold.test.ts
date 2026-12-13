import { expect, test } from 'bun:test'
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

// Guards the agreed screenshot-diff threshold (2%) and the three viewports in
// e2e/visual.e2e.ts, so the gate cannot be loosened without this test changing too.
const src = readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), '../e2e/visual.e2e.ts'), 'utf8')

test('agreed screenshot-diff threshold is 2% at the three viewports', () => {
  expect(src).toContain('const THRESHOLD = 0.02')
  expect(src).toContain('under 2%')
  expect(src).toContain('toBeLessThanOrEqual(THRESHOLD)')
  for (const size of ['1440x900', '1280x800', '1024x768']) expect(src).toContain(`'${size}'`)
})

test('a missing baseline fails unless regeneration is requested explicitly', () => {
  expect(src).toContain("process.env['PSYCHTOOL_UPDATE_BASELINES'] === '1'")
  expect(src).toMatch(/expect\(\s*existsSync\(file\),/)
  expect(src).toContain('.toBe(true)')
})
test('baselines are keyed by platform and never fall back to another platform', () => {
  expect(src).toContain("resolve(HERE, 'baselines', process.platform)")
})
