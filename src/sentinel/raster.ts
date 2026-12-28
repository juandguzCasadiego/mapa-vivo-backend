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
