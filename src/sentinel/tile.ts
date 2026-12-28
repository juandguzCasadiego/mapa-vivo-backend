import { LRUCache } from 'lru-cache'
import sharp from 'sharp'
import { contains } from '../geo/polygon.js'
import { MAX_LAT, MIN_LAT, squareAt, toUtm, zoneOfSquare, type LonLat, type UtmZone } from '../geo/utm.js'
import { openRaster, readWindow, type PixelWindow, type Raster } from './raster.js'
import { recentScenes, type Scene } from './scenes.js'
import { sharpenWindow } from './sharpen.js'

export const MIN_ZOOM = 11
export const MAX_ZOOM = 15
/** El doble de lo habitual, para que se vean nítidas en pantallas densas. */
const SIZE = 512
/** Cada cuántos píxeles se proyecta de forma exacta. Entre ellos se interpola. */
const STEP = 32
const SCENES_PER_SQUARE = 4

export function pixelToLonLat(z: number, x: number, y: number): LonLat {
  const scale = 2 ** z
  const lon = (x / scale) * 360 - 180
  const lat = (Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / scale))) * 180) / Math.PI
  return [lon, lat]
}

/** Pesos de Catmull-Rom para los cuatro vecinos de una posición entre dos píxeles. */
export function cubicWeights(t: number): [number, number, number, number] {
  return [
    ((-t + 2) * t - 1) * t * 0.5,
    ((3 * t - 5) * t * t + 2) * 0.5,
    ((-3 * t + 4) * t + 1) * t * 0.5,
    (t - 1) * t * t * 0.5,
  ]
}

/**
 * Copia un punto de la escena con interpolación bicúbica. El negro puro es la
 * marca de "sin dato" de Sentinel-2: junto a él se usa el píxel más cercano.
 */
export function copyPixel(
  source: PixelWindow,
  raster: Pick<Raster, 'west' | 'north'>,
  easting: number,
  northing: number,
  out: Uint8Array,
  offset: number,
): boolean {
  const { data, width, height } = source
  const x = (easting - raster.west) / source.resolution - source.left
  const y = (raster.north - northing) / source.resolution - source.top
  const column = Math.floor(x)
  const row = Math.floor(y)
  if (column < 0 || row < 0 || column >= width || row >= height) return false
  const nearest = (row * width + column) * 3
  if (data[nearest] === 0 && data[nearest + 1] === 0 && data[nearest + 2] === 0) return false

  let r = data[nearest]!
  let g = data[nearest + 1]!
  let b = data[nearest + 2]!
  const left = Math.floor(x - 0.5) - 1
  const top = Math.floor(y - 0.5) - 1
  if (left >= 0 && top >= 0 && left + 3 < width && top + 3 < height) {
    const across = cubicWeights(x - 0.5 - (left + 1))
    const down = cubicWeights(y - 0.5 - (top + 1))
    let sumR = 0
    let sumG = 0
    let sumB = 0
    let complete = true
    for (let j = 0; j < 4 && complete; j++) {
      for (let i = 0; i < 4; i++) {
        const at = ((top + j) * width + left + i) * 3
        const pr = data[at]!
        const pg = data[at + 1]!
        const pb = data[at + 2]!
        if (pr === 0 && pg === 0 && pb === 0) {
          complete = false
          break
        }
        const weight = across[i]! * down[j]!
        sumR += pr * weight
        sumG += pg * weight
        sumB += pb * weight
      }
    }
    if (complete) [r, g, b] = [sumR, sumG, sumB]
  }
  out[offset] = Math.min(255, Math.max(0, Math.round(r)))
  out[offset + 1] = Math.min(255, Math.max(0, Math.round(g)))
  out[offset + 2] = Math.min(255, Math.max(0, Math.round(b)))
  out[offset + 3] = 255
  return true
}

/** Centro, bordes y esquinas de la tesela, con el centro primero. */
function samplesOfTile(z: number, x: number, y: number): LonLat[] {
  return [0.5, 0, 1]
    .flatMap((dx) => [0.5, 0, 1].map((dy) => pixelToLonLat(z, x + dx, y + dy)))
    .filter(([, lat]) => lat >= MIN_LAT && lat < MAX_LAT)
}

/** Coordenadas UTM del centro de cada píxel de la tesela, en pares este y norte. */
export function projectTile(zone: UtmZone, z: number, x: number, y: number): Float64Array {
  const nodes = SIZE / STEP + 1
  const exact = Array.from({ length: nodes * nodes }, (_, i) => {
    const [lon, lat] = pixelToLonLat(z, x + (i % nodes) / (nodes - 1), y + Math.floor(i / nodes) / (nodes - 1))
    return toUtm(zone, lon, lat)
  })
  const points = new Float64Array(SIZE * SIZE * 2)
  for (let row = 0; row < SIZE; row++) {
    const v = (row + 0.5) / STEP
    const j = Math.floor(v)
    for (let column = 0; column < SIZE; column++) {
      const u = (column + 0.5) / STEP
      const i = Math.floor(u)
      const a = exact[j * nodes + i]!
      const b = exact[j * nodes + i + 1]!
      const c = exact[(j + 1) * nodes + i]!
      const d = exact[(j + 1) * nodes + i + 1]!
      const at = (row * SIZE + column) * 2
      for (const axis of [0, 1] as const) {
        const upper = a[axis] + (b[axis] - a[axis]) * (u - i)
        const lower = c[axis] + (d[axis] - c[axis]) * (u - i)
        points[at + axis] = upper + (lower - upper) * (v - j)
      }
    }
  }
  return points
}

async function paint(scene: Scene, points: Float64Array, out: Uint8Array): Promise<void> {
  let west = Infinity
  let south = Infinity
  let east = -Infinity
  let north = -Infinity
  for (let i = 0; i < points.length; i += 2) {
    const e = points[i]!
    const n = points[i + 1]!
    west = Math.min(west, e)
    east = Math.max(east, e)
    south = Math.min(south, n)
    north = Math.max(north, n)
  }
  const raster = await openRaster(scene.imageUrl)
  const found = await readWindow(raster, { west, south, east, north }, (north - south) / SIZE)
  if (!found) return
  const source = sharpenWindow(found)
  for (let i = 0; i < SIZE * SIZE; i++) {
    if (out[i * 4 + 3] !== 0) continue
    copyPixel(source, raster, points[i * 2]!, points[i * 2 + 1]!, out, i * 4)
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
    const points = projectTile(zoneOfSquare(square), z, x, y)
    const scenes = await recentScenes(square, maxCloudCover)
    const useful = scenes.filter((scene) => samples.some((point) => contains(scene.footprint, point)))
    for (const scene of useful.slice(0, SCENES_PER_SQUARE)) {
      await paint(scene, points, out)
      if (!hasGaps(out)) break
    }
  }
  return sharp(out, { raw: { width: SIZE, height: SIZE, channels: 4 } }).webp({ quality: 92 }).toBuffer()
}

const cache = new LRUCache<string, Promise<Buffer>>({ max: 600, ttl: 30 * 60_000 })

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
