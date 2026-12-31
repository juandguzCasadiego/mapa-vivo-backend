import { fromUrl, type GeoTIFF, type GeoTIFFImage } from 'geotiff'
import { LRUCache } from 'lru-cache'
import { UpstreamError } from '../lib/http.js'
import { useNativeInflate } from './inflate.js'

useNativeInflate()

export interface Raster {
  width: number
  height: number
  /** Northwest corner in UTM. */
  west: number
  north: number
  /** Meters per pixel of each level, from finest to coarsest. */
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

// Each file keeps up to 2 MB of what it downloads. The usual value is 6 MB.
const SOURCE_OPTIONS = { maxRanges: 0, cacheSize: 32 }

async function open(url: string): Promise<Raster> {
  const tiff: GeoTIFF = await fromUrl(url, SOURCE_OPTIONS)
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

const cache = new LRUCache<string, Promise<Raster>>({ max: 24, ttl: 60 * 60_000 })

export function openRaster(url: string): Promise<Raster> {
  let found = cache.get(url)
  if (!found) {
    found = open(url).catch((error: unknown) => {
      cache.delete(url)
      throw new UpstreamError('The Sentinel-2 image', String(error))
    })
    cache.set(url, found)
  }
  return found
}

interface Block {
  data: Uint8Array
  width: number
}

// Decompressing a block is the most expensive step and serves many neighboring tiles.
// Each RGB block takes 3 MB.
const blocks = new LRUCache<string, Promise<Block>>({ max: 24 })
const imageIds = new WeakMap<GeoTIFFImage, number>()
let lastImageId = 0

function readBlock(image: GeoTIFFImage, column: number, row: number): Promise<Block> {
  let id = imageIds.get(image)
  if (id === undefined) imageIds.set(image, (id = ++lastImageId))
  const key = `${id}/${column}/${row}`
  let found = blocks.get(key)
  if (!found) {
    const left = column * image.getTileWidth()
    const top = row * image.getTileHeight()
    const right = Math.min(image.getWidth(), left + image.getTileWidth())
    const bottom = Math.min(image.getHeight(), top + image.getTileHeight())
    found = image
      .readRasters({ window: [left, top, right, bottom], interleave: true })
      .then((data) => ({ data: data as unknown as Uint8Array, width: right - left }))
    blocks.set(key, found)
    found.catch(() => blocks.delete(key))
  }
  return found
}

// Extra neighbors that sharpening and interpolation need at the edge.
const MARGIN = 3

/** Reads the pixels covering the UTM rectangle. Returns null if it falls outside. */
export async function readWindow(
  raster: Raster,
  box: { west: number; south: number; east: number; north: number },
  targetResolution: number,
): Promise<PixelWindow | null> {
  // The coarsest level that still has at least the requested detail.
  const level = raster.levels.findLast((l) => l.resolution <= targetResolution * 1.2) ?? raster.levels[0]!
  const { image, resolution } = level
  const left = Math.max(0, Math.floor((box.west - raster.west) / resolution) - MARGIN)
  const top = Math.max(0, Math.floor((raster.north - box.north) / resolution) - MARGIN)
  const right = Math.min(image.getWidth(), Math.ceil((box.east - raster.west) / resolution) + MARGIN)
  const bottom = Math.min(image.getHeight(), Math.ceil((raster.north - box.south) / resolution) + MARGIN)
  if (right <= left || bottom <= top) return null

  const bands = image.getSamplesPerPixel()
  const width = right - left
  const data = new Uint8Array(width * (bottom - top) * bands)
  const blockWidth = image.getTileWidth()
  const blockHeight = image.getTileHeight()
  for (let row = Math.floor(top / blockHeight); row * blockHeight < bottom; row++) {
    for (let column = Math.floor(left / blockWidth); column * blockWidth < right; column++) {
      const block = await readBlock(image, column, row)
      const blockLeft = column * blockWidth
      const blockTop = row * blockHeight
      const from = Math.max(left, blockLeft)
      const to = Math.min(right, blockLeft + block.width)
      for (let y = Math.max(top, blockTop); y < Math.min(bottom, blockTop + blockHeight); y++) {
        const start = ((y - blockTop) * block.width + from - blockLeft) * bands
        data.set(block.data.subarray(start, start + (to - from) * bands), ((y - top) * width + from - left) * bands)
      }
    }
  }
  return { data, left, top, width, height: bottom - top, resolution }
}
