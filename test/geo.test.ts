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

describe('zonas UTM', () => {
  it('respeta la excepción del suroeste de Noruega', () => {
    expect(zoneAt(5, 60).number).toBe(32)
  })
  it('distingue los hemisferios', () => {
    expect(zoneAt(-74.1, 4.7)).toEqual({ number: 18, south: false })
    expect(zoneAt(-58.4, -34.6)).toEqual({ number: 21, south: true })
  })
  it('va y vuelve sin perder precisión', () => {
    const zone = zoneAt(-58.4, -34.6)
    const [lon, lat] = fromUtm(zone, ...toUtm(zone, -58.4, -34.6))
    expect(lon).toBeCloseTo(-58.4, 8)
    expect(lat).toBeCloseTo(-34.6, 8)
  })
  it('rechaza los polos', () => {
    expect(() => squareAt(0, 86)).toThrow(OutOfRangeError)
  })
})

describe('celdas', () => {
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
  it('la hectárea se divide en cuatro celdas de 50 m con código propio', () => {
    const big = cellAt(-74.0721, 4.711, 100)
    const ids = [[0.25, 0.25], [0.75, 0.25], [0.25, 0.75], [0.75, 0.75]].map(([dx, dy]) => {
      const [sw, , ne] = big.polygon as [LonLat, LonLat, LonLat]
      return cellAt(sw[0] + (ne[0] - sw[0]) * dx!, sw[1] + (ne[1] - sw[1]) * dy!, 50).id
    })
    expect(ids).toEqual(['SO', 'SE', 'NO', 'NE'].map((q) => `${big.id}-${q}`))
  })
  it('la hectárea contiene a su celda de 100 m²', () => {
    const big = cellAt(-74.0721, 4.711, 100).id
    const small = cellAt(-74.0721, 4.711, 10).id
    expect(big).toMatch(/^18NXL\d{6}$/)
    expect(small.slice(0, 8)).toBe(big.slice(0, 8))
    expect(small.slice(9, 12)).toBe(big.slice(8, 11))
  })
})

describe('cuadrícula', () => {
  it('separa las líneas por el tamaño pedido', () => {
    const grid = gridLines({ west: -74.075, south: 4.708, east: -74.07, north: 4.713 }, 100)
    expect(meters(grid.coordinates[0]![0]!, grid.coordinates[1]![0]!)).toBeCloseTo(100, -1)
  })
  it('se niega a dibujar un país entero', () => {
    expect(() => gridLines({ west: -79, south: -4, east: -67, north: 12 }, 100)).toThrow(GridTooDenseError)
  })
})

describe('huella de una escena', () => {
  const ring = (a: number, b: number): LonLat[] => [[a, a], [b, a], [b, b], [a, b], [a, a]]
  it('distingue dentro, fuera y huecos', () => {
    const footprint = { type: 'Polygon' as const, coordinates: [ring(0, 10), ring(4, 6)] }
    expect(contains(footprint, [2, 2])).toBe(true)
    expect(contains(footprint, [5, 5])).toBe(false)
    expect(contains(footprint, [11, 2])).toBe(false)
  })
  it('acepta huellas de varias partes', () => {
    const footprint = { type: 'MultiPolygon' as const, coordinates: [[ring(0, 1)], [ring(5, 6)]] }
    expect(contains(footprint, [5.5, 5.5])).toBe(true)
  })
})
