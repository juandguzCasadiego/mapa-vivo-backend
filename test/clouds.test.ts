import { expect, it } from 'vitest'
import { hiddenShare } from '../src/sentinel/clouds.js'

it('mide la parte tapada sin contar lo que no tiene dato', () => {
  expect(hiddenShare({ data: Uint8Array.from([4, 5, 9, 3, 0, 0]) })).toBe(0.5)
  expect(hiddenShare({ data: Uint8Array.from([4, 6]) })).toBe(0)
  expect(hiddenShare({ data: Uint8Array.from([0, 0]) })).toBe(1)
})
