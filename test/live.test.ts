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
