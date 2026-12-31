import { fromArrayBuffer } from 'geotiff'
import sharp from 'sharp'
import { beforeAll, expect, it, vi } from 'vitest'
import { toUtm, zoneAt } from '../src/geo/utm.js'
import type { Raster } from '../src/sentinel/raster.js'

const SIDE = 1024
const rasters = new Map<string, Raster>()
const opened: string[] = []

vi.mock('../src/sentinel/raster.js', async (original) => ({
  ...(await original<object>()),
  openRaster: async (url: string) => {
    opened.push(url)
    return rasters.get(url)!
  },
}))
vi.mock('../src/sentinel/scenes.js', () => ({
  recentScenes: async () =>
    ['nublada', 'despejada', 'vieja'].map((id) => ({
      cloudCover: 30,
      imageUrl: `${id}/TCI`,
      maskUrl: `${id}/SCL`,
      footprint: { type: 'Polygon', coordinates: [[[-180, -80], [180, -80], [180, 84], [-180, 84], [-180, -80]]] },
    })),
}))

const [z, x, y] = [14, 4820, 7977]

async function raster(resolution: number, channels: 1 | 3, color: (column: number) => number[]): Promise<Raster> {
  const { pixelToLonLat } = await import('../src/sentinel/tile.js')
  const center = pixelToLonLat(z, x + 0.5, y + 0.5)
  const [east, north] = toUtm(zoneAt(...center), ...center)
  const half = (SIDE * 10) / 2
  const side = (SIDE * 10) / resolution
  const data = Uint8Array.from(Array.from({ length: side * side }, (_, i) => color(i % side)).flat())
  const file = await sharp(data, { raw: { width: side, height: side, channels } })
    .toColourspace(channels === 1 ? 'b-w' : 'srgb')
    .tiff({ tile: true, tileWidth: 256, tileHeight: 256, compression: 'deflate' })
    .toBuffer()
  const image = await (await fromArrayBuffer(Uint8Array.from(file).buffer)).getImage()
  return { width: side, height: side, west: east - half, north: north + half, levels: [{ image, resolution }] }
}

beforeAll(async () => {
  rasters.set('nublada/TCI', await raster(10, 3, () => [200, 40, 40]))
  rasters.set('nublada/SCL', await raster(20, 1, (column) => [column < SIDE / 4 ? 9 : 4]))
  rasters.set('despejada/TCI', await raster(10, 3, () => [40, 200, 40]))
  rasters.set('despejada/SCL', await raster(20, 1, () => [4]))
})

it('picks the newest pass that is clear over the area', async () => {
  const { sentinelTile } = await import('../src/sentinel/tile.js')
  const tile = await sentinelTile(z, x, y, 40)
  const { data, info } = await sharp(tile).raw().toBuffer({ resolveWithObject: true })
  expect([info.width, info.height]).toEqual([512, 512])
  for (const column of [60, 450]) {
    const at = (256 * 512 + column) * info.channels
    expect(data[at]!).toBeLessThan(80)
    expect(data[at + 1]!).toBeGreaterThan(160)
  }
  expect(opened).not.toContain('nublada/TCI')
  expect(opened).not.toContain('vieja/SCL')
})

it('does not draw what nobody is waiting for', async () => {
  const { sentinelTile } = await import('../src/sentinel/tile.js')
  await expect(sentinelTile(z, x + 1, y, 40, () => false)).rejects.toThrow('Nobody is waiting')
})
