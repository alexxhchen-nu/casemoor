import { expect, test } from 'bun:test'
import { readdirSync, readFileSync } from 'node:fs'
import { join, relative, sep } from 'node:path'

// Validates: Requirements 6.4 (all colors come from tokens.css custom properties)
const HEX = /#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b/
const FUNC = /\b(?:rgb|rgba|hsl|hsla|hwb|lab|lch|oklab|oklch|color-mix)\s*\(/i

export function findRawColors(text: string): string[] {
  const hits: string[] = []
  for (const [index, line] of text.split('\n').entries()) {
    if (HEX.test(line) || FUNC.test(line)) hits.push(`${String(index + 1)}: ${line.trim()}`)
  }
  return hits
}

function sourceFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = join(dir, entry.name)
    if (entry.isDirectory()) return sourceFiles(full)
    return /\.(css|tsx)$/.test(entry.name) ? [full] : []
  })
}

test('detector flags hex and color functions', () => {
  expect(findRawColors('a { color: #fff; }')).toHaveLength(1)
  expect(findRawColors('a { color: #C42A00; }')).toHaveLength(1)
  expect(findRawColors('a { color: rgba(0, 0, 0, .5); }')).toHaveLength(1)
  expect(findRawColors('a { color: var(--ink); } <a href="#main">')).toHaveLength(0)
})

test('no raw color literals outside tokens.css', () => {
  const root = join(import.meta.dir)
  const offenders: string[] = []
  for (const file of sourceFiles(root)) {
    const rel = relative(root, file).split(sep).join('/')
    if (rel === 'styles/tokens.css') continue
    for (const hit of findRawColors(readFileSync(file, 'utf8'))) offenders.push(`${rel}:${hit}`)
  }
  expect(offenders).toEqual([])
})
