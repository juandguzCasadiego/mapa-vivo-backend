import { LRUCache } from 'lru-cache'
import type { Footprint } from '../geo/polygon.js'
import { fetchJson, fetchText } from '../lib/http.js'

const BUCKET = 'https://sentinel-cogs.s3.us-west-2.amazonaws.com'
const SOURCE = 'El archivo de Sentinel-2'
const MONTHS_BACK = 6
const MONTHS_PER_STEP = 2
const ENOUGH_SCENES = 10

export interface Scene {
  id: string
  capturedAt: string
  cloudCover: number
  satellite: string
  imageUrl: string
  /** Zona con datos. Muchas pasadas cubren solo una franja del cuadrado. */
  footprint: Footprint
}

interface StacItem {
  geometry: Footprint
  properties: { datetime: string; platform: string; 'eo:cloud_cover'?: number }
}

export function parsePrefixes(xml: string): string[] {
  return [...xml.matchAll(/<CommonPrefixes><Prefix>([^<]+)<\/Prefix>/g)].map((m) => m[1]!)
}

export function monthPrefixes(square: string, now: Date, count: number): string[] {
  const zone = Number(square.slice(0, 2))
  return Array.from({ length: count }, (_, i) => {
    const month = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - i, 1))
    const path = `${month.getUTCFullYear()}/${month.getUTCMonth() + 1}`
    return `sentinel-s2-l2a-cogs/${zone}/${square[2]}/${square.slice(3)}/${path}/`
  })
}
