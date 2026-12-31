import { Cooldown } from '../lib/cooldown.js'
import { fetchJson, RateLimitError } from '../lib/http.js'
import { createThrottle } from '../lib/throttle.js'

export interface Aircraft {
  id: string
  callsign: string | null
  type: string | null
  lon: number
  lat: number
  /** Meters. Zero when on the ground. */
  altitude: number | null
  /** Kilometers per hour. */
  speed: number | null
  heading: number | null
  /** Seconds since the last position received. */
  age: number
}

export interface RawAircraft {
  hex: string
  flight?: string | null
  t?: string | null
  lat?: number | null
  lon?: number | null
  alt_baro?: number | string | null
  gs?: number | null
  track?: number | null
  seen_pos?: number | null
}

const SOURCE = 'adsb.fi'
const MAX_AGE_SECONDS = 60

export function parseAircraft(raw: RawAircraft[]): Aircraft[] {
  const parsed: Aircraft[] = []
  for (const item of raw) {
    if (item.lat == null || item.lon == null) continue
    const age = item.seen_pos ?? 0
    if (age > MAX_AGE_SECONDS) continue
    parsed.push({
      id: item.hex,
      callsign: item.flight?.trim() || null,
      type: item.t ?? null,
      lon: item.lon,
      lat: item.lat,
      altitude:
        item.alt_baro === 'ground' ? 0 : typeof item.alt_baro === 'number' ? Math.round(item.alt_baro * 0.3048) : null,
      speed: item.gs == null ? null : Math.round(item.gs * 1.852),
      heading: item.track ?? null,
      age,
    })
  }
  return parsed
}

// adsb.fi allows one request per second. The margin keeps clear of the limit.
const throttle = createThrottle(1_200)
// Rejections also count toward the limit, so insisting makes the block longer.
const cooldown = new Cooldown(30_000, 5 * 60_000)

/** Requests only if there is no active pause. Checked when leaving the queue. */
async function query(url: string): Promise<{ ac?: RawAircraft[] }> {
  if (cooldown.remainingMs > 0) throw new RateLimitError(SOURCE, cooldown.remainingMs)
  try {
    const body = await fetchJson<{ ac?: RawAircraft[] }>(SOURCE, url, 10_000)
    cooldown.reset()
    return body
  } catch (error) {
    if (!(error instanceof RateLimitError)) throw error
    cooldown.start(error.retryInMs)
    throw new RateLimitError(SOURCE, cooldown.remainingMs)
  }
}

export async function aircraftNear(lon: number, lat: number, radiusNm: number): Promise<Aircraft[]> {
  const url = `https://opendata.adsb.fi/api/v3/lat/${lat}/lon/${lon}/dist/${radiusNm}`
  const body = cooldown.remainingMs > 0 ? await query(url) : await throttle(() => query(url))
  return parseAircraft(body.ac ?? [])
}
