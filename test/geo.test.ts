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
