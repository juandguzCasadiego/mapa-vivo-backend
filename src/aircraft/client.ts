import { fetchJson } from '../lib/http.js'
import { createThrottle } from '../lib/throttle.js'

export interface Aircraft {
  id: string
  callsign: string | null
  type: string | null
  lon: number
  lat: number
  /** Metros. Cero cuando está en tierra. */
  altitude: number | null
  /** Kilómetros por hora. */
  speed: number | null
  heading: number | null
  /** Segundos desde la última posición recibida. */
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
