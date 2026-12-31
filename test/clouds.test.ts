import { expect, it } from 'vitest'
import { hiddenShare } from '../src/sentinel/clouds.js'

it('measures the covered share without counting pixels that have no data', () => {
  expect(hiddenShare({ data: Uint8Array.from([4, 5, 9, 3, 0, 0]) })).toBe(0.5)
  expect(hiddenShare({ data: Uint8Array.from([4, 6]) })).toBe(0)
  expect(hiddenShare({ data: Uint8Array.from([0, 0]) })).toBe(1)
})
