import { describe, expect, it } from 'vitest'
import { monthPrefixes, parsePrefixes } from '../src/sentinel/scenes.js'
import { copyPixel, pixelToLonLat } from '../src/sentinel/tile.js'

describe('búsqueda de escenas', () => {
  it('retrocede de mes cruzando el año', () => {
    expect(monthPrefixes('04QFJ', new Date('2026-01-31T12:00:00Z'), 2)).toEqual([
      'sentinel-s2-l2a-cogs/4/Q/FJ/2026/1/',
      'sentinel-s2-l2a-cogs/4/Q/FJ/2025/12/',
    ])
  })
  it('lee las carpetas del listado de S3', () => {
    const xml =
      '<R><Prefix>a/</Prefix><CommonPrefixes><Prefix>a/b/</Prefix></CommonPrefixes><CommonPrefixes><Prefix>a/c/</Prefix></CommonPrefixes></R>'
    expect(parsePrefixes(xml)).toEqual(['a/b/', 'a/c/'])
  })
})

describe('teselas', () => {
  it('ubica las esquinas del mundo', () => {
    expect(pixelToLonLat(0, 0, 0)[1]).toBeCloseTo(85.0511, 3)
    expect(pixelToLonLat(1, 1, 1)).toEqual([0, 0])
  })
  it('copia el píxel y deja transparente lo que no tiene dato', () => {
    const source = { data: Uint8Array.from([9, 8, 7, 0, 0, 0]), left: 0, top: 0, width: 2, height: 1, resolution: 10 }
    const raster = { west: 0, north: 10 }
    const out = new Uint8Array(8)
    expect(copyPixel(source, raster, 5, 5, out, 0)).toBe(true)
    expect(copyPixel(source, raster, 15, 5, out, 4)).toBe(false)
    expect(copyPixel(source, raster, 25, 5, out, 4)).toBe(false)
    expect([...out]).toEqual([9, 8, 7, 255, 0, 0, 0, 0])
  })
})
