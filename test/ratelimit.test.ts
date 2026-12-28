import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { aircraftNear } from '../src/aircraft/client.js'
import { Cooldown } from '../src/lib/cooldown.js'
import { retryAfterMs } from '../src/lib/http.js'

beforeEach(() => void vi.useFakeTimers())
afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it('duplica la pausa hasta el máximo y la reinicia con un éxito', () => {
  const cooldown = new Cooldown(30_000, 100_000)
  const pauses = [1, 2, 3, 4].map(() => {
    cooldown.start()
    return cooldown.remainingMs
  })
  expect(pauses).toEqual([30_000, 60_000, 100_000, 100_000])
  cooldown.reset()
  cooldown.start(45_000)
  expect(cooldown.remainingMs).toBe(45_000)
})

it('lee Retry-After en segundos, como fecha o ausente', () => {
  const now = Date.parse('2026-12-28T20:00:00Z')
  expect(retryAfterMs('20', now)).toBe(20_000)
  expect(retryAfterMs('Mon, 28 Dec 2026 20:01:00 GMT', now)).toBe(60_000)
  expect(retryAfterMs(null, now)).toBe(0)
  expect(retryAfterMs('pronto', now)).toBe(0)
})

it('no vuelve a consultar adsb.fi durante la pausa', async () => {
  const request = vi
    .fn()
    .mockResolvedValueOnce(new Response('', { status: 429 }))
    .mockResolvedValue(new Response('{"ac":[]}'))
  vi.stubGlobal('fetch', request)
  await expect(aircraftNear(0, 0, 50)).rejects.toThrow('Nuevo intento en 30 segundos')
  await vi.advanceTimersByTimeAsync(10_000)
  await expect(aircraftNear(0, 0, 50)).rejects.toThrow('Nuevo intento en 20 segundos')
  expect(request).toHaveBeenCalledTimes(1)
  await vi.advanceTimersByTimeAsync(20_000)
  await expect(aircraftNear(0, 0, 50)).resolves.toEqual([])
  expect(request).toHaveBeenCalledTimes(2)
})
