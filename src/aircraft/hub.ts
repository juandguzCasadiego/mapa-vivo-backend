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

interface Channel {
  zone: Zone
  listeners: Set<Send>
  timer: NodeJS.Timeout | null
  last: Message | null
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
      channel = { zone, listeners: new Set(), timer: null, last: null }
      this.channels.set(zone.key, channel)
      void this.poll(channel)
    }
    channel.listeners.add(send)
    if (channel.last) send(channel.last)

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
    try {
      message = { type: 'aircraft', at: new Date().toISOString(), items: await this.source(lon, lat, radiusNm) }
    } catch (error) {
      message = { type: 'error', message: error instanceof Error ? error.message : String(error) }
    }
    channel.last = message
    for (const send of channel.listeners) send(message)
    // Puede haberse quedado sin clientes mientras llegaba la respuesta.
    if (this.channels.get(channel.zone.key) !== channel) return
    channel.timer = setTimeout(() => void this.poll(channel), this.intervalMs)
  }
}
