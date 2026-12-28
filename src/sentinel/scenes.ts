import { LRUCache } from 'lru-cache'
import type { Footprint } from '../geo/polygon.js'
import { fetchJson, fetchText } from '../lib/http.js'

const BUCKET = 'https://sentinel-cogs.s3.us-west-2.amazonaws.com'
const CATALOG = 'https://earth-search.aws.element84.com/v1/search'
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
  id: string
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

function toScene(id: string, prefix: string, item: Omit<StacItem, 'id'>): Scene {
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

async function readScene(prefix: string): Promise<Scene> {
  const id = prefix.split('/').at(-2)!
  return toScene(id, prefix, await fetchJson<StacItem>(SOURCE, `${BUCKET}/${prefix}${id}.json`))
}

async function scenesOfMonth(prefix: string): Promise<Scene[]> {
  const xml = await fetchText(SOURCE, `${BUCKET}/?list-type=2&delimiter=/&prefix=${prefix}`)
  const results = await Promise.allSettled(parsePrefixes(xml).map(readScene))
  return results.flatMap((r) => (r.status === 'fulfilled' ? [r.value] : []))
}

/** Dirección de una escena a partir de su nombre, por ejemplo S2B_18NTM_20261221_0_L2A. */
export function scenePrefix(id: string): string | null {
  const match = /^S2[A-D]_(\d{1,2})([A-Z])([A-Z]{2})_(\d{4})(\d{2})\d{2}_\d+_L2A$/.exec(id)
  if (!match) return null
  const [, zone, band, square, year, month] = match
  return `sentinel-s2-l2a-cogs/${Number(zone)}/${band}/${square}/${year}/${Number(month)}/${id}/`
}

export function searchUrl(square: string, maxCloudCover: number, now: Date): string {
  const since = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - MONTHS_BACK, now.getUTCDate()))
  const query = {
    // El catálogo escribe las zonas 1 a 9 sin cero inicial.
    'grid:code': { eq: `MGRS-${Number(square.slice(0, 2))}${square.slice(2)}` },
    'eo:cloud_cover': { lte: maxCloudCover },
  }
  const params = new URLSearchParams({
    collections: 'sentinel-2-l2a',
    limit: String(ENOUGH_SCENES),
    sortby: '-properties.datetime',
    datetime: `${since.toISOString().slice(0, 19)}Z/..`,
    query: JSON.stringify(query),
    fields: 'id,geometry,properties.datetime,properties.platform,properties.eo:cloud_cover,-assets,-links',
  })
  return `${CATALOG}?${params}`
}

/** Una sola consulta de pocos KB. Recorrer el archivo exige unas veinte. */
async function searchCatalog(square: string, maxCloudCover: number): Promise<Scene[]> {
  const url = searchUrl(square, maxCloudCover, new Date())
  const { features } = await fetchJson<{ features: StacItem[] }>('El catálogo de Sentinel-2', url, 8_000)
  return features.flatMap((item) => {
    const prefix = scenePrefix(item.id)
    return prefix ? [toScene(item.id, prefix, item)] : []
  })
}

/** Una pasada reprocesada aparece varias veces. Deja una por satélite, zona con datos y momento. */
export function withoutRepeats<T extends Pick<Scene, 'capturedAt' | 'satellite' | 'footprint'>>(scenes: T[]): T[] {
  const seen = new Set<string>()
  return scenes.filter(({ capturedAt, satellite, footprint }) => {
    const key = `${satellite}/${capturedAt.slice(0, 16)}/${JSON.stringify(footprint)}`
    return seen.has(key) ? false : seen.add(key)
  })
}

async function findScenes(square: string, maxCloudCover: number): Promise<Scene[]> {
  const scenes = await searchCatalog(square, maxCloudCover).catch(() => listArchive(square, maxCloudCover))
  return withoutRepeats(scenes.sort((a, b) => b.capturedAt.localeCompare(a.capturedAt)))
}

async function listArchive(square: string, maxCloudCover: number): Promise<Scene[]> {
  const usable: Scene[] = []
  const months = monthPrefixes(square, new Date(), MONTHS_BACK)
  for (let i = 0; i < months.length && usable.length < ENOUGH_SCENES; i += MONTHS_PER_STEP) {
    const found = await Promise.all(months.slice(i, i + MONTHS_PER_STEP).map(scenesOfMonth))
    usable.push(...found.flat().filter((scene) => scene.cloudCover <= maxCloudCover))
  }
  return usable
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
