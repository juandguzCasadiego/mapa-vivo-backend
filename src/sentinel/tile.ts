import { setImmediate as nextTurn } from 'node:timers/promises'
import { LRUCache } from 'lru-cache'
import sharp from 'sharp'
import { contains } from '../geo/polygon.js'
import { RecentFirstQueue } from '../lib/queue.js'
import { MAX_LAT, MIN_LAT, squareAt, toUtm, zoneOfSquare, type LonLat, type UtmZone } from '../geo/utm.js'
import { hiddenMask } from './clouds.js'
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

/** Píxeles que se pintan antes de ceder el turno a otras peticiones. */
const PIXELS_PER_TURN = SIZE * 64

function isMarked({ raster, window }: { raster: Raster; window: PixelWindow }, easting: number, northing: number): boolean {
  const column = Math.floor((easting - raster.west) / window.resolution) - window.left
  const row = Math.floor((raster.north - northing) / window.resolution) - window.top
  if (column < 0 || row < 0 || column >= window.width || row >= window.height) return false
  return window.data[row * window.width + column] === 1
}

/** Bajo este porcentaje no vale la pena descargar el mapa de nubes. */
const CLEAR_SCENE = 1

/**
 * Pinta los píxeles que faltan. Lo tapado por nubes queda en "covered" por si
 * ninguna otra pasada muestra ese punto despejado.
 */
async function paint(scene: Scene, points: Float64Array, out: Uint8Array, covered: Uint8Array): Promise<void> {
  let west = Infinity
  let south = Infinity
  let east = -Infinity
  let north = -Infinity
  for (let i = 0; i < SIZE * SIZE; i++) {
    if (out[i * 4 + 3] !== 0) continue
    const e = points[i * 2]!
    const n = points[i * 2 + 1]!
    if (e < west) west = e
    if (e > east) east = e
    if (n < south) south = n
    if (n > north) north = n
  }
  if (west === Infinity) return
  const box = { west, south, east, north }
  const resolution = (points[points.length - 2]! - points[0]!) / SIZE
  const readMask = async () => {
    if (scene.cloudCover < CLEAR_SCENE) return null
    const raster = await openRaster(scene.maskUrl)
    const window = await readWindow(raster, box, Math.max(20, resolution))
    return window && { raster, window: hiddenMask(window) }
  }
  const [raster, mask] = await Promise.all([
    openRaster(scene.imageUrl),
    // Sin mapa de nubes la imagen sigue sirviendo.
    readMask().catch(() => null),
  ])
  const found = await readWindow(raster, box, resolution)
  if (!found) return
  const source = sharpenWindow(found)
  for (let i = 0; i < SIZE * SIZE; i++) {
    if (i % PIXELS_PER_TURN === 0) await nextTurn()
    const at = i * 4
    if (out[at + 3] !== 0) continue
    const e = points[i * 2]!
    const n = points[i * 2 + 1]!
    if (!mask || !isMarked(mask, e, n)) copyPixel(source, raster, e, n, out, at)
    else if (covered[at + 3] === 0) copyPixel(source, raster, e, n, covered, at)
  }
}

function countGaps(out: Uint8Array): number {
  let gaps = 0
  for (let i = 3; i < out.length; i += 4) if (out[i] === 0) gaps++
  return gaps
}

function fillGaps(out: Uint8Array, covered: Uint8Array): void {
  for (let at = 0; at < out.length; at += 4) {
    if (out[at + 3] === 0) out.set(covered.subarray(at, at + 4), at)
  }
}

async function render(z: number, x: number, y: number, maxCloudCover: number): Promise<Buffer> {
  const out = new Uint8Array(SIZE * SIZE * 4)
  const covered = new Uint8Array(SIZE * SIZE * 4)
  const samples = samplesOfTile(z, x, y)
  for (const square of new Set(samples.map(([lon, lat]) => squareAt(lon, lat)))) {
    if (countGaps(out) === 0) break
    const points = projectTile(zoneOfSquare(square), z, x, y)
    const scenes = await recentScenes(square, maxCloudCover)
    const useful = scenes.filter((scene) => samples.some((point) => contains(scene.footprint, point)))
    for (const scene of useful.slice(0, SCENES_PER_SQUARE)) {
      await paint(scene, points, out, covered)
      if (countGaps(out) === 0) break
    }
  }
  fillGaps(out, covered)
  // El esfuerzo mínimo usa una cuarta parte de la CPU con un tamaño parecido.
  return sharp(out, { raw: { width: SIZE, height: SIZE, channels: 4 } }).webp({ quality: 90, effort: 1 }).toBuffer()
}

interface Entry {
  image: Promise<Buffer>
  pending: boolean
  /** Peticiones que esperan esta tesela. Si todas se cancelan, no se dibuja. */
  waiting: (() => boolean)[]
}

const cache = new LRUCache<string, Entry>({ max: 600, ttl: 30 * 60_000 })
const queue = new RecentFirstQueue(2)

/** Tesela con la pasada más reciente. Los huecos se llenan con pasadas anteriores. */
export function sentinelTile(
  z: number,
  x: number,
  y: number,
  maxCloudCover: number,
  wanted: () => boolean = () => true,
): Promise<Buffer> {
  const key = `${z}/${x}/${y}/${maxCloudCover}`
  const found = cache.get(key)
  if (found) {
    if (found.pending) found.waiting.push(wanted)
    return found.image
  }
  const waiting = [wanted]
  const image = queue.run(
    () => render(z, x, y, maxCloudCover),
    () => waiting.some((stillWanted) => stillWanted()),
  )
  const entry: Entry = { image, pending: true, waiting }
  cache.set(key, entry)
  image
    .catch(() => {
      if (cache.get(key) === entry) cache.delete(key)
    })
    .finally(() => {
      entry.pending = false
      waiting.length = 0
    })
  return image
}
