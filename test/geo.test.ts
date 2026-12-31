import { describe, expect, it } from 'vitest'
import { cellAt } from '../src/geo/cell.js'
import { GridTooDenseError, gridLines } from '../src/geo/grid.js'
import { contains } from '../src/geo/polygon.js'
import { fromUtm, OutOfRangeError, squareAt, toUtm, zoneAt, type LonLat } from '../src/geo/utm.js'

const RADIUS = 6_371_000
function meters([lon1, lat1]: LonLat, [lon2, lat2]: LonLat): number {
  const rad = Math.PI / 180
  const dx = (lon2 - lon1) * rad * Math.cos(((lat1 + lat2) / 2) * rad)
  const dy = (lat2 - lat1) * rad
  return Math.hypot(dx, dy) * RADIUS
}

describe('UTM zones', () => {
  it('respects the exception of southwest Norway', () => {
    expect(zoneAt(5, 60).number).toBe(32)
  })
  it('tells the hemispheres apart', () => {
    expect(zoneAt(-74.1, 4.7)).toEqual({ number: 18, south: false })
    expect(zoneAt(-58.4, -34.6)).toEqual({ number: 21, south: true })
  })
  it('goes and comes back without losing precision', () => {
    const zone = zoneAt(-58.4, -34.6)
    const [lon, lat] = fromUtm(zone, ...toUtm(zone, -58.4, -34.6))
    expect(lon).toBeCloseTo(-58.4, 8)
    expect(lat).toBeCloseTo(-34.6, 8)
  })
  it('rejects the poles', () => {
    expect(() => squareAt(0, 86)).toThrow(OutOfRangeError)
  })
})

describe('cells', () => {
  const places: [string, number, number][] = [
    ['Bogotá', -74.0721, 4.711],
    ['Buenos Aires', -58.3816, -34.6037],
    ['Tokio', 139.6917, 35.6895],
    ['Reikiavik', -21.9426, 64.1466],
  ]
  for (const [name, lon, lat] of places) {
    for (const size of [100, 50, 10] as const) {
      it(`mide ${size} m por lado y contiene el punto en ${name}`, () => {
        const cell = cellAt(lon, lat, size)
        expect(meters(cell.polygon[0]!, cell.polygon[1]!) / size).toBeCloseTo(1, 1)
        expect(meters(cell.polygon[1]!, cell.polygon[2]!) / size).toBeCloseTo(1, 1)
        expect(meters(cell.center, [lon, lat])).toBeLessThan(size * 0.72)
        expect(cellAt(...cell.center, size).id).toBe(cell.id)
      })
    }
  }
  it('the hectare splits into four 50 m cells with their own code', () => {
    const big = cellAt(-74.0721, 4.711, 100)
    const ids = [[0.25, 0.25], [0.75, 0.25], [0.25, 0.75], [0.75, 0.75]].map(([dx, dy]) => {
      const [sw, , ne] = big.polygon as [LonLat, LonLat, LonLat]
      return cellAt(sw[0] + (ne[0] - sw[0]) * dx!, sw[1] + (ne[1] - sw[1]) * dy!, 50).id
    })
    expect(ids).toEqual(['SO', 'SE', 'NO', 'NE'].map((q) => `${big.id}-${q}`))
  })
  it('the hectare contains its 100 m² cell', () => {
    const big = cellAt(-74.0721, 4.711, 100).id
    const small = cellAt(-74.0721, 4.711, 10).id
    expect(big).toMatch(/^18NXL\d{6}$/)
    expect(small.slice(0, 8)).toBe(big.slice(0, 8))
    expect(small.slice(9, 12)).toBe(big.slice(8, 11))
  })
})

describe('grid', () => {
  it('spaces the lines by the requested size', () => {
    const grid = gridLines({ west: -74.075, south: 4.708, east: -74.07, north: 4.713 }, 100)
    expect(meters(grid.coordinates[0]![0]!, grid.coordinates[1]![0]!)).toBeCloseTo(100, -1)
  })
  it('refuses to draw a whole country', () => {
    expect(() => gridLines({ west: -79, south: -4, east: -67, north: 12 }, 100)).toThrow(GridTooDenseError)
  })
})

describe('footprint of a scene', () => {
  const ring = (a: number, b: number): LonLat[] => [[a, a], [b, a], [b, b], [a, b], [a, a]]
  it('tells inside, outside and holes apart', () => {
    const footprint = { type: 'Polygon' as const, coordinates: [ring(0, 10), ring(4, 6)] }
    expect(contains(footprint, [2, 2])).toBe(true)
    expect(contains(footprint, [5, 5])).toBe(false)
    expect(contains(footprint, [11, 2])).toBe(false)
  })
  it('accepts footprints with several parts', () => {
    const footprint = { type: 'MultiPolygon' as const, coordinates: [[ring(0, 1)], [ring(5, 6)]] }
    expect(contains(footprint, [5.5, 5.5])).toBe(true)
  })
})
