import type { Page } from '@playwright/test'

// WCAG 2.x contrast measured from computed styles in the page (same method as the
// legacy web/scripts/contrast.js, rewritten for web2). Text: >= 4.5:1, or >= 3:1 when
// large (>= 24px, or >= 18.66px and bold). Non-text (1.4.11): control borders, the
// current-item and selected-tab indicators and the focus ring: >= 3:1.

export interface ContrastRow {
  kind: string
  where: string
  text: string
  fg: string
  bg: string
  ratio: number
  need: number
  pass: boolean
}

interface InPageArgs {
  label: string
  scope: string | null
}

// Measures text and non-text indicators inside `scope` (default: the whole body).
function measureInPage({ label, scope }: InPageArgs): ContrastRow[] {
  type Rgba = [number, number, number, number]
  const out: ContrastRow[] = []
  const parse = (value: string): Rgba | null => {
    const m = /rgba?\(([^)]+)\)/.exec(value)
    const body = m?.[1]
    if (body === undefined) return null
    const v = body.split(/[\s,/]+/).filter(Boolean).map(Number)
    return [v[0] ?? 0, v[1] ?? 0, v[2] ?? 0, v[3] ?? 1]
  }
  const over = (top: Rgba, bottom: Rgba): Rgba => {
    const a = top[3]
    return [
      top[0] * a + bottom[0] * (1 - a),
      top[1] * a + bottom[1] * (1 - a),
      top[2] * a + bottom[2] * (1 - a),
      1,
    ]
  }
  const channel = (x: number): number => {
    const s = x / 255
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4)
  }
  const lum = (c: Rgba): number => 0.2126 * channel(c[0]) + 0.7152 * channel(c[1]) + 0.0722 * channel(c[2])
  const ratio = (a: Rgba, b: Rgba): number => {
    const x = lum(a)
    const y = lum(b)
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)
  }
  const hex = (c: Rgba): string =>
    '#' + [c[0], c[1], c[2]].map((x) => Math.round(x).toString(16).padStart(2, '0')).join('').toUpperCase()
  // Effective background: composite every translucent layer up to the first opaque one.
  const effectiveBg = (el: Element): Rgba => {
    const layers: Rgba[] = []
    for (let e: Element | null = el; e; e = e.parentElement) {
      const c = parse(getComputedStyle(e).backgroundColor)
      if (c && c[3] > 0) {
        layers.push(c)
        if (c[3] >= 1) break
      }
    }
    let bg: Rgba = [255, 255, 255, 1]
    for (let i = layers.length - 1; i >= 0; i--) {
      bg = over(layers[i], bg)
    }
    return bg
  }
  const opacity = (el: Element): number => {
    let o = 1
    for (let e: Element | null = el; e; e = e.parentElement) o *= Number(getComputedStyle(e).opacity)
    return o
  }
  const path = (el: Element): string => {
    const parts: string[] = []
    for (let e: Element | null = el; e && e !== document.body && parts.length < 4; e = e.parentElement) {
      const cls = [...e.classList].slice(0, 2)
      parts.unshift(e.tagName.toLowerCase() + (e.id ? '#' + e.id : cls.length ? '.' + cls.join('.') : ''))
    }
    return parts.join(' > ')
  }
  const visible = (el: Element): boolean =>
    el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }) && el.getClientRects().length > 0
  const ownText = (el: Element): string =>
    [...el.childNodes]
      .filter((n) => n.nodeType === Node.TEXT_NODE)
      .map((n) => n.textContent ?? '')
      .join('')
      .replace(/\s+/g, ' ')
      .trim()
  const roots = scope ? [...document.querySelectorAll(scope)] : [document.body]
  const seen = new Set<Element>()
  for (const root of roots) {
    for (const el of [root, ...root.querySelectorAll('*')]) {
      if (seen.has(el)) continue
      seen.add(el)
      if (['SCRIPT', 'STYLE', 'OPTION', 'NOSCRIPT'].includes(el.tagName) || !visible(el)) continue
      let text = ownText(el)
      if (!text && el instanceof HTMLTextAreaElement) text = el.value.trim()
      if (!text && el instanceof HTMLInputElement && ['text', 'date', ''].includes(el.type)) text = el.value
      if (!text && el instanceof HTMLSelectElement) text = el.selectedOptions.item(0)?.text ?? ''
      if (!text) continue
      const cs = getComputedStyle(el)
      const fg0 = parse(cs.color)
      if (!fg0) continue
      const bg = effectiveBg(el)
      const fg = over([fg0[0], fg0[1], fg0[2], fg0[3] * opacity(el)], bg)
      const px = parseFloat(cs.fontSize)
      const large = px >= 24 || (px >= 18.66 && Number(cs.fontWeight) >= 700)
      const need = large ? 3 : 4.5
      const r = ratio(fg, bg)
      out.push({
        kind: `${label}:text`,
        where: path(el),
        text: text.slice(0, 50),
        fg: hex(fg),
        bg: hex(bg),
        ratio: Math.round(r * 100) / 100,
        need,
        pass: r >= need,
      })
    }
  }
  // Non-text indicators: color of the indicator against the surface it sits on.
  const indicator = (el: Element, color: string, what: string): void => {
    const c = parse(color)
    if (!c || !visible(el)) return
    const bg = effectiveBg(el.parentElement ?? el)
    const r = ratio(over(c, bg), bg)
    out.push({
      kind: `${label}:indicator`,
      where: `${what} ${path(el)}`,
      text: '',
      fg: hex(over(c, bg)),
      bg: hex(bg),
      ratio: Math.round(r * 100) / 100,
      need: 3,
      pass: r >= 3,
    })
  }
  const within = (selector: string): Element[] =>
    roots.flatMap((root) => [...root.querySelectorAll(selector), ...(root.matches(selector) ? [root] : [])])
  for (const e of within('.tab[aria-selected="true"]')) indicator(e, getComputedStyle(e).borderBottomColor, 'selected tab underline')
  for (const e of within('.rail-button[aria-current="true"]')) {
    const cs = getComputedStyle(e)
    indicator(e, cs.borderLeftColor, 'current section bar')
  }
  for (const e of within('input:not([type=checkbox]):not([type=file]),select,textarea,.secondary-button:enabled,.primary-button:enabled')) {
    indicator(e, getComputedStyle(e).borderTopColor, 'control border')
  }
  return out
}

export async function auditContrast(page: Page, label: string): Promise<ContrastRow[]> {
  await page.evaluate(() => document.fonts.ready)
  await page.mouse.move(0, 0)
  return page.evaluate(measureInPage, { label, scope: null })
}

// Hover state of one control of each kind; measures that control's own text.
export async function auditHover(page: Page, label: string): Promise<ContrastRow[]> {
  const out: ContrastRow[] = []
  const selectors = ['.secondary-button:enabled', '.primary-button:enabled', '.rail-button:not([aria-current="true"])', '.tab:not([aria-selected="true"])']
  for (const selector of selectors) {
    const target = page.locator(selector).filter({ visible: true }).first()
    if ((await target.count()) === 0) continue
    await target.scrollIntoViewIfNeeded()
    await target.hover({ timeout: 3000 })
    out.push(...(await page.evaluate(measureInPage, { label: `${label}:hover`, scope: `${selector}:hover` })))
  }
  await page.mouse.move(0, 0)
  return out
}

// Tabs through the page and measures the focus ring on every stop: >= 2px, >= 3:1
// against the surface around the element (outline-offset keeps the ring off the element).
export async function auditFocusRings(page: Page, label: string, maxTabs = 80): Promise<ContrastRow[]> {
  const out: ContrastRow[] = []
  await page.evaluate(() => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
  })
  const seen = new Set<string>()
  for (let i = 0; i < maxTabs; i++) {
    await page.keyboard.press('Tab')
    const row = await page.evaluate((lbl: string): (ContrastRow & { key: string }) | null => {
      const el = document.activeElement
      if (!el || el === document.body) return null
      const parse = (value: string): number[] =>
        (/rgba?\(([^)]+)\)/.exec(value)?.[1] ?? '0,0,0').split(/[\s,/]+/).filter(Boolean).map(Number)
      const channel = (x: number): number => {
        const s = x / 255
        return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4)
      }
      const lum = (c: number[]): number => 0.2126 * channel(c[0] ?? 0) + 0.7152 * channel(c[1] ?? 0) + 0.0722 * channel(c[2] ?? 0)
      const bgOf = (start: Element | null): number[] => {
        const layers: number[][] = []
        for (let e = start; e; e = e.parentElement) {
          const c = parse(getComputedStyle(e).backgroundColor)
          const a = c[3] ?? 1
          if (a > 0) {
            layers.push(c)
            if (a >= 1) break
          }
        }
        let bg = [255, 255, 255]
        for (let i2 = layers.length - 1; i2 >= 0; i2--) {
          const l = layers[i2] ?? [0, 0, 0]
          const a = l[3] ?? 1
          bg = [0, 1, 2].map((k) => (l[k] ?? 0) * a + (bg[k] ?? 0) * (1 - a))
        }
        return bg
      }
      const cs = getComputedStyle(el)
      const parts: string[] = []
      for (let e: Element | null = el; e && e !== document.body && parts.length < 3; e = e.parentElement) {
        parts.unshift(e.tagName.toLowerCase() + (e.classList[0] ? '.' + e.classList[0] : ''))
      }
      const where = parts.join(' > ')
      const text = ((el as HTMLElement).innerText || (el as HTMLInputElement).value || el.getAttribute('aria-label') || '').slice(0, 40)
      const key = `${where}|${text}`
      const width = parseFloat(cs.outlineWidth)
      const offset = parseFloat(cs.outlineOffset)
      const ring = parse(cs.outlineColor)
      // The ring sits in the parent's surface when it is offset away from the element.
      const against = bgOf(offset > 0 ? el.parentElement : el)
      const x = lum(ring)
      const y = lum(against)
      const r = (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)
      const hex = (c: number[]): string => '#' + c.slice(0, 3).map((v) => Math.round(v).toString(16).padStart(2, '0')).join('').toUpperCase()
      const drawn = cs.outlineStyle !== 'none' && width >= 2
      return {
        key,
        kind: `${lbl}:focus-ring`,
        where,
        text,
        fg: hex(ring),
        bg: hex(against),
        ratio: drawn ? Math.round(r * 100) / 100 : 0,
        need: 3,
        pass: drawn && r >= 3,
      }
    }, label)
    if (!row) continue
    if (seen.has(row.key)) break
    seen.add(row.key)
    out.push({ kind: row.kind, where: row.where, text: row.text, fg: row.fg, bg: row.bg, ratio: row.ratio, need: row.need, pass: row.pass })
  }
  await page.evaluate(() => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
  })
  return out
}

export function summarize(rows: readonly ContrastRow[]): { failures: ContrastRow[]; min: ContrastRow | undefined } {
  const failures = rows.filter((row) => !row.pass)
  // Smallest margin over the requirement, not the smallest raw ratio: a 3:1 large-text
  // row is not "worse" than a 4.5:1 normal-text row at the same ratio.
  const min = rows.reduce<ContrastRow | undefined>(
    (best, row) => (best === undefined || row.ratio - row.need < best.ratio - best.need ? row : best),
    undefined,
  )
  return { failures, min }
}

export function describe(row: ContrastRow): string {
  return `${row.kind} ${row.where} "${row.text}" fg ${row.fg} on ${row.bg} = ${String(row.ratio)}:1 (need ${String(row.need)})`
}
