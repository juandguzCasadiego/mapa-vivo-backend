import type { Aircraft } from './client.js'

export interface View {
  lon: number
  lat: number
  radiusNm: number
}

export interface Zone extends View {
  key: string
}

export type Message =
  | { type: 'aircraft'; at: string; items: Aircraft[] }
  | { type: 'error'; message: string }

type Send = (message: Message) => void
type Source = (lon: number, lat: number, radiusNm: number) => Promise<Aircraft[]>

const MAX_ZONES = 40

/**
 * Ajusta la vista a una zona fija para que clientes cercanos compartan consulta.
 * El radio incluye el margen que se pierde al redondear el centro.
 */
export function zoneFor(view: View): Zone {
  const steps = [
    { radius: 50, step: 0.25 },
    { radius: 100, step: 0.5 },
    { radius: 250, step: 1 },
  ]
  const fit = steps.find((s) => view.radiusNm + s.step * 43 <= s.radius) ?? steps.at(-1)!
  const lon = Math.round(view.lon / fit.step) * fit.step
  const lat = Math.round(view.lat / fit.step) * fit.step
  return { lon, lat, radiusNm: fit.radius, key: `${lon},${lat},${fit.radius}` }
}
