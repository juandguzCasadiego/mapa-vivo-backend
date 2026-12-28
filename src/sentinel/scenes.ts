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
  /** Clasificación de cada píxel, con nubes y sombras. */
  maskUrl: string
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

async function readScene(prefix: string): Promise<Scene> {
  const id = prefix.split('/').at(-2)!
  const item = await fetchJson<StacItem>(SOURCE, `${BUCKET}/${prefix}${id}.json`)
  return {
    id,
    capturedAt: item.properties.datetime,
    cloudCover: item.properties['eo:cloud_cover'] ?? 100,
    satellite: item.properties.platform,
    imageUrl: `${BUCKET}/${prefix}TCI.tif`,
    maskUrl: `${BUCKET}/${prefix}SCL.tif`,
    footprint: item.geometry,
  }
}

async function scenesOfMonth(prefix: string): Promise<Scene[]> {
  const xml = await fetchText(SOURCE, `${BUCKET}/?list-type=2&delimiter=/&prefix=${prefix}`)
  const results = await Promise.allSettled(parsePrefixes(xml).map(readScene))
  return results.flatMap((r) => (r.status === 'fulfilled' ? [r.value] : []))
}

async function findScenes(square: string, maxCloudCover: number): Promise<Scene[]> {
  const usable: Scene[] = []
  const months = monthPrefixes(square, new Date(), MONTHS_BACK)
  for (let i = 0; i < months.length && usable.length < ENOUGH_SCENES; i += MONTHS_PER_STEP) {
    const found = await Promise.all(months.slice(i, i + MONTHS_PER_STEP).map(scenesOfMonth))
    usable.push(...found.flat().filter((scene) => scene.cloudCover <= maxCloudCover))
  }
  return usable.sort((a, b) => b.capturedAt.localeCompare(a.capturedAt))
}

// Se guarda la promesa para que varias teselas simultáneas compartan una sola búsqueda.
const cache = new LRUCache<string, Promise<Scene[]>>({ max: 500, ttl: 30 * 60_000 })

/** Escenas recientes del cuadrado, de la más nueva a la más vieja. */
export function recentScenes(square: string, maxCloudCover: number): Promise<Scene[]> {
  const key = `${square}:${maxCloudCover}`
  let found = cache.get(key)
  if (!found) {
    found = findScenes(square, maxCloudCover)
    cache.set(key, found)
    found.catch(() => cache.delete(key))
  }
  return found
}
