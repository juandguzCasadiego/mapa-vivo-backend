import { expect, it } from 'vitest'
import { hiddenMask } from '../src/sentinel/clouds.js'

it('tapa la nube y 60 metros alrededor', () => {
  const data = new Uint8Array(100).fill(4)
  data[5 * 10 + 1] = 9
  const { data: mask } = hiddenMask({ data, left: 0, top: 0, width: 10, height: 10, resolution: 20 })
  expect([...mask.subarray(50, 60)]).toEqual([1, 1, 1, 1, 1, 0, 0, 0, 0, 0])
  expect(mask[1 * 10 + 1]).toBe(0)
  expect(mask[2 * 10 + 1]).toBe(1)
  // No debe dar la vuelta a la fila anterior.
  expect(mask[4 * 10 + 9]).toBe(0)
})
