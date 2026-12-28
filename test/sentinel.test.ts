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
