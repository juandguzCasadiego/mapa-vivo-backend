import { fromUrl, type GeoTIFF, type GeoTIFFImage } from 'geotiff'
import { LRUCache } from 'lru-cache'
import { UpstreamError } from '../lib/http.js'

export interface Raster {
  width: number
  height: number
  /** Esquina noroeste en UTM. */
  west: number
  north: number
  /** Metros por píxel de cada nivel, del más fino al más grueso. */
  levels: { image: GeoTIFFImage; resolution: number }[]
}

export interface PixelWindow {
  data: Uint8Array
  left: number
  top: number
  width: number
  height: number
  resolution: number
}

async function open(url: string): Promise<Raster> {
  const tiff: GeoTIFF = await fromUrl(url)
  const base = await tiff.getImage(0)
  const [west, north] = base.getOrigin() as [number, number]
  const extent = base.getWidth() * Math.abs(base.getResolution()[0]!)
  const count = await tiff.getImageCount()
  const images = await Promise.all(Array.from({ length: count }, (_, i) => tiff.getImage(i)))
  return {
    width: base.getWidth(),
    height: base.getHeight(),
    west,
    north,
    levels: images
      .map((image) => ({ image, resolution: extent / image.getWidth() }))
      .sort((a, b) => a.resolution - b.resolution),
  }
}

const cache = new LRUCache<string, Promise<Raster>>({ max: 60, ttl: 60 * 60_000 })

export function openRaster(url: string): Promise<Raster> {
  let found = cache.get(url)
  if (!found) {
    found = open(url).catch((error: unknown) => {
      cache.delete(url)
      throw new UpstreamError('La imagen de Sentinel-2', String(error))
    })
    cache.set(url, found)
  }
  return found
}

// Vecinos extra que necesitan el realce y la interpolación en el borde.
const MARGIN = 3

/** Lee los píxeles RGB que cubren el rectángulo UTM. Devuelve null si cae fuera. */
export async function readWindow(
  raster: Raster,
  box: { west: number; south: number; east: number; north: number },
  targetResolution: number,
): Promise<PixelWindow | null> {
  // El nivel más grueso que todavía tenga al menos el detalle pedido.
  const level = raster.levels.findLast((l) => l.resolution <= targetResolution * 1.2) ?? raster.levels[0]!
  const { image, resolution } = level
  const left = Math.max(0, Math.floor((box.west - raster.west) / resolution) - MARGIN)
  const top = Math.max(0, Math.floor((raster.north - box.north) / resolution) - MARGIN)
  const right = Math.min(image.getWidth(), Math.ceil((box.east - raster.west) / resolution) + MARGIN)
  const bottom = Math.min(image.getHeight(), Math.ceil((raster.north - box.south) / resolution) + MARGIN)
  if (right <= left || bottom <= top) return null

  const data = await image.readRasters({ window: [left, top, right, bottom], interleave: true })
  return {
    data: data as unknown as Uint8Array,
    left,
    top,
    width: right - left,
    height: bottom - top,
    resolution,
  }
}
