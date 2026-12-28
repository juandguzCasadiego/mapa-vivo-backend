import { describe, expect, it } from 'vitest'
import { toUtm, zoneAt } from '../src/geo/utm.js'
import { monthPrefixes, parsePrefixes, scenePrefix, searchUrl, withoutRepeats } from '../src/sentinel/scenes.js'
import { copyPixel, cubicWeights, pixelToLonLat, projectTile } from '../src/sentinel/tile.js'

describe('búsqueda de escenas', () => {
  it('retrocede de mes cruzando el año', () => {
    expect(monthPrefixes('04QFJ', new Date('2026-01-31T12:00:00Z'), 2)).toEqual([
      'sentinel-s2-l2a-cogs/4/Q/FJ/2026/1/',
      'sentinel-s2-l2a-cogs/4/Q/FJ/2025/12/',
    ])
  })
  it('quita la misma pasada reprocesada pero no otra franja', () => {
    const area = (x: number) => ({ type: 'Polygon' as const, coordinates: [[[x, 0], [1, 0], [1, 1], [x, 0]]] as [number, number][][] })
    const scene = (capturedAt: string, x = 0) => ({ capturedAt, satellite: 'sentinel-2a', footprint: area(x) })
    const list = [scene('2026-12-25T15:31:10Z'), scene('2026-12-25T15:31:12Z'), scene('2026-12-25T15:31:12Z', 0.5), scene('2026-12-20T15:31:10Z')]
    expect(withoutRepeats(list)).toEqual([list[0], list[2], list[3]])
  })
  it('deduce la dirección de una escena', () => {
    expect(scenePrefix('S2B_18NTM_20261221_0_L2A')).toBe('sentinel-s2-l2a-cogs/18/N/TM/2026/12/S2B_18NTM_20261221_0_L2A/')
    expect(scenePrefix('S2A_4QFJ_20260105_1_L2A')).toBe('sentinel-s2-l2a-cogs/4/Q/FJ/2026/1/S2A_4QFJ_20260105_1_L2A/')
    expect(scenePrefix('otra')).toBeNull()
  })
  it('consulta el catálogo por cuadrado, nubosidad y fecha', () => {
    const params = new URL(searchUrl('18NTM', 40, new Date('2026-12-28T12:00:00Z'))).searchParams
    expect(JSON.parse(params.get('query')!)).toEqual({ 'grid:code': { eq: 'MGRS-18NTM' }, 'eo:cloud_cover': { lte: 40 } })
    expect(searchUrl('04QFJ', 40, new Date())).toContain('MGRS-4QFJ')
    expect(params.get('datetime')).toBe('2026-06-28T00:00:00Z/..')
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
  it('proyecta cada píxel con un error menor a un metro', () => {
    const [z, x, y] = [11, 602, 997]
    const zone = zoneAt(...pixelToLonLat(z, x + 0.5, y + 0.5))
    const points = projectTile(zone, z, x, y)
    for (const [column, row] of [[0, 0], [17, 301], [255, 256], [511, 511]] as const) {
      const exact = toUtm(zone, ...pixelToLonLat(z, x + (column + 0.5) / 512, y + (row + 0.5) / 512))
      const at = (row * 512 + column) * 2
      expect(Math.hypot(points[at]! - exact[0], points[at + 1]! - exact[1])).toBeLessThan(1)
    }
  })
  it('interpola entre píxeles vecinos', () => {
    const data = Uint8Array.from(Array.from({ length: 16 }, (_, i) => Array(3).fill(10 + (i % 4) * 20)).flat())
    const source = { data, left: 0, top: 0, width: 4, height: 4, resolution: 10 }
    const out = new Uint8Array(4)
    expect(copyPixel(source, { west: 0, north: 40 }, 20, 20, out, 0)).toBe(true)
    expect([...out]).toEqual([40, 40, 40, 255])
    expect(cubicWeights(0.3).reduce((sum, w) => sum + w, 0)).toBeCloseTo(1, 10)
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
