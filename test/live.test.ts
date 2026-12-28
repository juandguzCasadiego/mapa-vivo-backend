import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { parseAircraft } from '../src/aircraft/client.js'
import { AircraftHub, zoneFor } from '../src/aircraft/hub.js'
import { defaultTime, latestTime, SATELLITES } from '../src/clouds/layers.js'
import { RateLimitError } from '../src/lib/http.js'
import { createThrottle } from '../src/lib/throttle.js'

describe('nubes', () => {
  it('toma el final del último periodo', () => {
    const xml =
      '<Domain>2026-12-27/2026-12-27T10:00:00Z/PT10M,2026-12-27T10:20:00Z/2026-12-28T03:40:00Z/PT10M</Domain>'
    expect(latestTime(xml)).toBe('2026-12-28T03:40:00Z')
  })
  it('lee la hora por defecto de EUMETSAT', () => {
    const xml =
      '<Dimension name="time" default="2026-12-28T19:00:00Z" units="ISO8601" nearestValue="1">2024-09-23T00:00:00.000Z/2026-12-28T19:00:00.000Z/PT10M</Dimension>'
    expect(defaultTime(xml)).toBe('2026-12-28T19:00:00Z')
    expect(defaultTime('<Layer></Layer>')).toBeNull()
  })
  it('cubre todas las longitudes sin huecos ni cruces', () => {
    const edges = SATELLITES.map((s) => [s.bounds[0], s.bounds[2]]).sort((a, b) => a[0]! - b[0]!)
    expect(edges[0]![0]).toBe(-180)
    expect(edges.at(-1)![1]).toBe(180)
    for (let i = 1; i < edges.length; i++) expect(edges[i]![0]).toBe(edges[i - 1]![1])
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

describe('reparto de aviones', () => {
  beforeEach(() => void vi.useFakeTimers())
  afterEach(() => void vi.useRealTimers())

  it('comparte la consulta y para cuando se va el último cliente', async () => {
    const source = vi.fn().mockResolvedValue([])
    const hub = new AircraftHub(source, 1000)
    const view = { lon: 0, lat: 0, radiusNm: 10 }
    const first = vi.fn()
    const second = vi.fn()
    const leaveFirst = hub.subscribe(view, first)
    const leaveSecond = hub.subscribe(view, second)
    await vi.advanceTimersByTimeAsync(1000)
    expect(source).toHaveBeenCalledTimes(2)
    expect(first).toHaveBeenCalledTimes(2)
    leaveFirst()
    expect(hub.activeZones).toBe(1)
    leaveSecond()
    await vi.advanceTimersByTimeAsync(5000)
    expect(source).toHaveBeenCalledTimes(2)
    expect(hub.activeZones).toBe(0)
  })

  it('informa el fallo y vuelve a intentar', async () => {
    const source = vi.fn().mockRejectedValueOnce(new Error('caído')).mockResolvedValue([])
    const hub = new AircraftHub(source, 1000)
    const send = vi.fn()
    const leave = hub.subscribe({ lon: 0, lat: 0, radiusNm: 10 }, send)
    await vi.advanceTimersByTimeAsync(1000)
    expect(send.mock.calls.map(([m]) => m.type)).toEqual(['error', 'aircraft'])
    leave()
  })

  it('conserva el último lote y espera lo que pide el límite', async () => {
    const source = vi.fn().mockResolvedValueOnce([]).mockRejectedValueOnce(new RateLimitError('adsb.fi', 30_000)).mockResolvedValue([])
    const hub = new AircraftHub(source, 1000)
    const view = { lon: 0, lat: 0, radiusNm: 10 }
    const leave = hub.subscribe(view, vi.fn())
    await vi.advanceTimersByTimeAsync(5000)
    expect(source).toHaveBeenCalledTimes(2)
    const late = vi.fn()
    const leaveLate = hub.subscribe(view, late)
    expect(late.mock.calls.map(([m]) => m.type)).toEqual(['aircraft', 'error'])
    expect(late.mock.calls[0]![0].ageMs).toBe(5000)
    await vi.advanceTimersByTimeAsync(26_000)
    expect(source).toHaveBeenCalledTimes(3)
    leave()
    leaveLate()
  })

  it('respeta la pausa entre consultas aunque una falle', async () => {
    const throttle = createThrottle(1000)
    const starts: number[] = []
    const begin = Date.now()
    const task = (fail: boolean) => async () => {
      starts.push(Date.now() - begin)
      if (fail) throw new Error('caído')
    }
    const results = Promise.allSettled([throttle(task(true)), throttle(task(false)), throttle(task(false))])
    await vi.advanceTimersByTimeAsync(3000)
    expect((await results).map((r) => r.status)).toEqual(['rejected', 'fulfilled', 'fulfilled'])
    expect(starts).toEqual([0, 1000, 2000])
  })
})
