import { expect, it } from 'vitest'
import { isHidden } from '../src/sentinel/clouds.js'

it('detecta la nube y su borde', () => {
  const data = new Uint8Array(100).fill(4)
  data[5 * 10 + 5] = 9
  const mask = { data, left: 0, top: 0, width: 10, height: 10, resolution: 20 }
  const raster = { west: 0, north: 200 }
  expect(isHidden(mask, raster, 110, 90)).toBe(true)
  expect(isHidden(mask, raster, 50, 90)).toBe(true)
  expect(isHidden(mask, raster, 30, 90)).toBe(false)
  expect(isHidden(mask, raster, 110, 190)).toBe(false)
})
