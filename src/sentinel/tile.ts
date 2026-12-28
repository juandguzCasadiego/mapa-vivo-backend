import { LRUCache } from 'lru-cache'
import sharp from 'sharp'
import { contains } from '../geo/polygon.js'
import { MAX_LAT, MIN_LAT, squareAt, toUtm, zoneOfSquare, type LonLat } from '../geo/utm.js'
import { openRaster, readWindow, type PixelWindow, type Raster } from './raster.js'
import { recentScenes, type Scene } from './scenes.js'

export const MIN_ZOOM = 11
export const MAX_ZOOM = 15
const SIZE = 256
const SCENES_PER_SQUARE = 4

export function pixelToLonLat(z: number, x: number, y: number): LonLat {
  const scale = 2 ** z
  const lon = (x / scale) * 360 - 180
  const lat = (Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / scale))) * 180) / Math.PI
  return [lon, lat]
}

/** Copia un píxel de la escena. El negro puro es la marca de "sin dato" de Sentinel-2. */
export function copyPixel(
  source: PixelWindow,
  raster: Pick<Raster, 'west' | 'north'>,
  easting: number,
  northing: number,
  out: Uint8Array,
  offset: number,
): boolean {
  const column = Math.floor((easting - raster.west) / source.resolution) - source.left
  const row = Math.floor((raster.north - northing) / source.resolution) - source.top
  if (column < 0 || row < 0 || column >= source.width || row >= source.height) return false
  const at = (row * source.width + column) * 3
  const r = source.data[at]!
  const g = source.data[at + 1]!
  const b = source.data[at + 2]!
  if (r === 0 && g === 0 && b === 0) return false
  out[offset] = r
  out[offset + 1] = g
  out[offset + 2] = b
  out[offset + 3] = 255
  return true
}

/** Centro, bordes y esquinas de la tesela, con el centro primero. */
function samplesOfTile(z: number, x: number, y: number): LonLat[] {
  return [0.5, 0, 1]
    .flatMap((dx) => [0.5, 0, 1].map((dy) => pixelToLonLat(z, x + dx, y + dy)))
    .filter(([, lat]) => lat >= MIN_LAT && lat < MAX_LAT)
}

async function paint(scene: Scene, points: [number, number][], out: Uint8Array): Promise<void> {
  let west = Infinity
  let south = Infinity
  let east = -Infinity
  let north = -Infinity
  for (const [e, n] of points) {
    west = Math.min(west, e)
    east = Math.max(east, e)
    south = Math.min(south, n)
    north = Math.max(north, n)
  }
  const raster = await openRaster(scene.imageUrl)
  const source = await readWindow(raster, { west, south, east, north }, (north - south) / SIZE)
  if (!source) return
  for (let i = 0; i < points.length; i++) {
    if (out[i * 4 + 3] !== 0) continue
    copyPixel(source, raster, points[i]![0], points[i]![1], out, i * 4)
  }
}

function hasGaps(out: Uint8Array): boolean {
  for (let i = 3; i < out.length; i += 4) if (out[i] === 0) return true
  return false
}

async function render(z: number, x: number, y: number, maxCloudCover: number): Promise<Buffer> {
  const out = new Uint8Array(SIZE * SIZE * 4)
  const samples = samplesOfTile(z, x, y)
  for (const square of new Set(samples.map(([lon, lat]) => squareAt(lon, lat)))) {
    if (!hasGaps(out)) break
    const zone = zoneOfSquare(square)
    const points = Array.from({ length: SIZE * SIZE }, (_, i) => {
      const [lon, lat] = pixelToLonLat(z, x + ((i % SIZE) + 0.5) / SIZE, y + (Math.floor(i / SIZE) + 0.5) / SIZE)
      return toUtm(zone, lon, lat)
    })
    const scenes = await recentScenes(square, maxCloudCover)
    const useful = scenes.filter((scene) => samples.some((point) => contains(scene.footprint, point)))
    for (const scene of useful.slice(0, SCENES_PER_SQUARE)) {
      await paint(scene, points, out)
      if (!hasGaps(out)) break
    }
  }
  return sharp(out, { raw: { width: SIZE, height: SIZE, channels: 4 } }).webp({ quality: 88 }).toBuffer()
}

const cache = new LRUCache<string, Promise<Buffer>>({ max: 2000, ttl: 30 * 60_000 })

/** Tesela con la pasada más reciente. Los huecos se llenan con pasadas anteriores. */
export function sentinelTile(z: number, x: number, y: number, maxCloudCover: number): Promise<Buffer> {
  const key = `${z}/${x}/${y}/${maxCloudCover}`
  let found = cache.get(key)
  if (!found) {
    found = render(z, x, y, maxCloudCover)
    cache.set(key, found)
    found.catch(() => cache.delete(key))
  }
  return found
}
