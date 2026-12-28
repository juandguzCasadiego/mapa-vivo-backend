import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { parseAircraft } from '../src/aircraft/client.js'
import { AircraftHub, zoneFor } from '../src/aircraft/hub.js'
import { latestTime } from '../src/clouds/layers.js'
import { createThrottle } from '../src/lib/throttle.js'

describe('nubes', () => {
  it('toma el final del último periodo', () => {
    const xml =
      '<Domain>2026-12-27/2026-12-27T10:00:00Z/PT10M,2026-12-27T10:20:00Z/2026-12-28T03:40:00Z/PT10M</Domain>'
    expect(latestTime(xml)).toBe('2026-12-28T03:40:00Z')
  })
  it('acepta un instante suelto y un listado vacío', () => {
    expect(latestTime('<Domain>2026-12-28T03:40:00Z</Domain>')).toBe('2026-12-28T03:40:00Z')
    expect(latestTime('<Domain></Domain>')).toBeNull()
  })
})

describe('aviones', () => {
  it('convierte unidades y descarta los que no tienen posición reciente', () => {
    const parsed = parseAircraft([
      { hex: 'a', flight: 'AVA123  ', t: 'A320', lat: 4, lon: -74, alt_baro: 10000, gs: 100, track: 90, seen_pos: 1 },
      { hex: 'b', lat: 4, lon: -74, alt_baro: 'ground' },
      { hex: 'c' },
      { hex: 'd', lat: 1, lon: 1, seen_pos: 300 },
    ])
    expect(parsed.map((a) => a.id)).toEqual(['a', 'b'])
    expect(parsed[0]).toMatchObject({ callsign: 'AVA123', altitude: 3048, speed: 185 })
    expect(parsed[1]).toMatchObject({ altitude: 0, callsign: null })
  })

  it('agrupa vistas cercanas en la misma zona', () => {
    expect(zoneFor({ lon: -74.05, lat: 4.7, radiusNm: 20 }).key).toBe(zoneFor({ lon: -74.1, lat: 4.75, radiusNm: 22 }).key)
    expect(zoneFor({ lon: 0, lat: 0, radiusNm: 9000 }).radiusNm).toBe(250)
  })
})
