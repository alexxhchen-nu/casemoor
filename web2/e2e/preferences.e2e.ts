import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import { createCase, uniqueCaseId } from './helpers'

// Validates: Requirements 6.10, 6.11
// Accessibility preferences, emulated in a real browser.

async function loadWithCase(page: Page): Promise<void> {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/')
  await createCase(page, uniqueCaseId('e2e-pref'))
}

// A probe element carries an inline transition, animation and smooth scroll. Only the
// stylesheet's !important preference rule can turn these off, so the probe proves the
// rule works and is not just asserting an app that happens to have no motion.
async function probe(page: Page): Promise<{ transition: string; animation: string; scroll: string; rootScroll: string }> {
  return page.evaluate(() => {
    const el = document.createElement('div')
    el.setAttribute('data-testid', 'motion-probe')
    el.style.transition = 'opacity 1s linear'
    el.style.animation = 'probe-spin 1s linear infinite'
    el.style.scrollBehavior = 'smooth'
    document.body.appendChild(el)
    const cs = getComputedStyle(el)
    const result = {
      transition: cs.transitionDuration,
      animation: cs.animationName,
      scroll: cs.scrollBehavior,
      rootScroll: getComputedStyle(document.documentElement).scrollBehavior,
    }
    el.remove()
    return result
  })
}

test('prefers-reduced-motion: reduce removes transitions, animations and smooth scrolling', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await loadWithCase(page)
  // Baseline: the probe really is animated when the preference is off.
  expect(await probe(page)).toEqual({ transition: '1s', animation: 'probe-spin', scroll: 'smooth', rootScroll: 'auto' })

  await page.emulateMedia({ reducedMotion: 'reduce' })
  expect(await page.evaluate(() => matchMedia('(prefers-reduced-motion: reduce)').matches)).toBe(true)
  expect(await probe(page)).toEqual({ transition: '0s', animation: 'none', scroll: 'auto', rootScroll: 'auto' })

  // Every real element, including pseudo-elements: no transition time, no animation, no smooth scroll.
  const offenders = await page.evaluate(() => {
    const bad: string[] = []
    for (const el of document.querySelectorAll('*')) {
      for (const pseudo of [null, '::before', '::after']) {
        const cs = getComputedStyle(el, pseudo)
        const durations = cs.transitionDuration.split(',').map((d) => d.trim())
        if (durations.some((d) => d !== '0s')) bad.push(`${el.tagName}${pseudo ?? ''} transition ${cs.transitionDuration}`)
        if (cs.animationName !== 'none') bad.push(`${el.tagName}${pseudo ?? ''} animation ${cs.animationName}`)
        if (cs.scrollBehavior === 'smooth') bad.push(`${el.tagName}${pseudo ?? ''} scroll-behavior smooth`)
      }
    }
    return bad
  })
  expect(offenders).toEqual([])
  expect(await page.evaluate(() => document.getAnimations().length)).toBe(0)
})

// Playwright 1.65 has no emulateMedia option for prefers-reduced-transparency, so the
// feature is set through the DevTools protocol.
async function setReducedTransparency(page: Page, value: 'reduce' | 'no-preference'): Promise<void> {
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-transparency', value }] })
}

async function surfaces(page: Page): Promise<{ topbarAlpha: number; topbarBlur: string; translucent: string[]; blurred: string[] }> {
  return page.evaluate(() => {
    const alpha = (c: string): number => {
      const m = /rgba?\(([^)]+)\)/.exec(c)
      const v = (m?.[1] ?? '').split(/[\s,/]+/).filter(Boolean).map(Number)
      return v[3] ?? 1
    }
    const bar = document.querySelector('.topbar')
    const cs = bar ? getComputedStyle(bar) : null
    const translucent: string[] = []
    const blurred: string[] = []
    for (const el of document.querySelectorAll('*')) {
      const s = getComputedStyle(el)
      const a = alpha(s.backgroundColor)
      if (a > 0 && a < 1) translucent.push(`${el.tagName}.${el.className} ${s.backgroundColor}`)
      if (s.backdropFilter !== 'none' && s.backdropFilter !== '') blurred.push(`${el.tagName}.${el.className} ${s.backdropFilter}`)
    }
    return { topbarAlpha: cs ? alpha(cs.backgroundColor) : -1, topbarBlur: cs?.backdropFilter ?? '', translucent, blurred }
  })
}

test('prefers-reduced-transparency: reduce makes every surface opaque and removes blur', async ({ page }) => {
  await loadWithCase(page)
  await setReducedTransparency(page, 'no-preference')
  expect(await page.evaluate(() => matchMedia('(prefers-reduced-transparency: reduce)').matches)).toBe(false)
  // Baseline: the chrome really is translucent and blurred without the preference.
  const normal = await surfaces(page)
  expect(normal.topbarAlpha).toBeLessThan(1)
  expect(normal.topbarBlur).not.toBe('none')

  await setReducedTransparency(page, 'reduce')
  expect(await page.evaluate(() => matchMedia('(prefers-reduced-transparency: reduce)').matches)).toBe(true)
  const reduced = await surfaces(page)
  expect(reduced.topbarAlpha).toBe(1)
  expect(reduced.topbarBlur).toBe('none')
  expect(reduced.translucent).toEqual([])
  expect(reduced.blurred).toEqual([])
})
