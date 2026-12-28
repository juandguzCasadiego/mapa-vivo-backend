import { RateLimitError } from '../lib/http.js'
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
  | { type: 'aircraft'; at: string; ageMs: number; items: Aircraft[] }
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

interface Channel {
  zone: Zone
  listeners: Set<Send>
  timer: NodeJS.Timeout | null
  /** Último lote bueno. Se conserva aunque las consultas siguientes fallen. */
  batch: { time: number; items: Aircraft[] } | null
  error: string | null
}

/** La antigüedad permite a quien llega tarde saber que el lote no es nuevo. */
function batchMessage({ time, items }: { time: number; items: Aircraft[] }): Message {
  return { type: 'aircraft', at: new Date(time).toISOString(), ageMs: Date.now() - time, items }
}

/** Una sola consulta periódica por zona, repartida entre todos sus clientes. */
export class AircraftHub {
  private channels = new Map<string, Channel>()

  constructor(
    private readonly source: Source,
    private readonly intervalMs: number,
  ) {}

  subscribe(view: View, send: Send): () => void {
    const zone = zoneFor(view)
    let channel = this.channels.get(zone.key)
    if (!channel) {
      if (this.channels.size >= MAX_ZONES) {
        send({ type: 'error', message: 'Hay demasiadas zonas activas. Intenta de nuevo en un momento.' })
        return () => {}
      }
      channel = { zone, listeners: new Set(), timer: null, batch: null, error: null }
      this.channels.set(zone.key, channel)
      void this.poll(channel)
    }
    channel.listeners.add(send)
    if (channel.batch) send(batchMessage(channel.batch))
    if (channel.error) send({ type: 'error', message: channel.error })

    const joined = channel
    return () => {
      joined.listeners.delete(send)
      if (joined.listeners.size > 0) return
      if (joined.timer) clearTimeout(joined.timer)
      if (this.channels.get(zone.key) === joined) this.channels.delete(zone.key)
    }
  }

  get activeZones(): number {
    return this.channels.size
  }

  private async poll(channel: Channel): Promise<void> {
    const { lon, lat, radiusNm } = channel.zone
    let message: Message
    let wait = this.intervalMs
    try {
      channel.batch = { items: await this.source(lon, lat, radiusNm), time: Date.now() }
      channel.error = null
      message = batchMessage(channel.batch)
    } catch (error) {
      channel.error = error instanceof Error ? error.message : String(error)
      message = { type: 'error', message: channel.error }
      if (error instanceof RateLimitError) wait = Math.max(wait, error.retryInMs)
    }
    for (const send of channel.listeners) send(message)
    // Puede haberse quedado sin clientes mientras llegaba la respuesta.
    if (this.channels.get(channel.zone.key) !== channel) return
    channel.timer = setTimeout(() => void this.poll(channel), wait)
  }
}
