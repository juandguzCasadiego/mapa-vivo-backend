import { fromArrayBuffer } from 'geotiff'
import sharp from 'sharp'
import { expect, it } from 'vitest'
import { readWindow } from '../src/sentinel/raster.js'

it('builds a window that crosses several blocks', async () => {
  const size = 600
  const pixels = Uint8Array.from({ length: size * size * 3 }, (_, i) => (i * 31 + Math.floor(i / 1800) * 7) % 251)
  const file = await sharp(pixels, { raw: { width: size, height: size, channels: 3 } })
    .tiff({ tile: true, tileWidth: 256, tileHeight: 256, compression: 'deflate' })
    .toBuffer()
  const image = await (await fromArrayBuffer(Uint8Array.from(file).buffer)).getImage()
  const raster = { width: size, height: size, west: 0, north: 6000, levels: [{ image, resolution: 10 }] }
  const found = (await readWindow(raster, { west: 2000, east: 5400, north: 4000, south: 100 }, 10))!
  expect([found.left, found.top, found.width, found.height]).toEqual([197, 197, 346, 396])
  for (const [x, y] of [[0, 0], [58, 59], [59, 60], [345, 395]] as const) {
    const at = (y * found.width + x) * 3
    const source = ((found.top + y) * size + found.left + x) * 3
    expect([...found.data.subarray(at, at + 3)]).toEqual([...pixels.subarray(source, source + 3)])
  }
})
