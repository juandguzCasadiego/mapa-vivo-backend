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
