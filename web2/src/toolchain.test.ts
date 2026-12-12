import { expect, test } from 'bun:test'
import fc from 'fast-check'

test('toolchain runs bun test', () => {
  expect(1 + 1).toBe(2)
})

test('fast-check: reversing twice is identity', () => {
  fc.assert(
    fc.property(fc.array(fc.integer()), (xs) => {
      expect([...xs].reverse().reverse()).toEqual(xs)
    }),
  )
})
