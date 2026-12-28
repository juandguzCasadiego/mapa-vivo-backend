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
