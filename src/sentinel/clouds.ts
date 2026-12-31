import { openRaster, readWindow, type PixelWindow } from './raster.js'
import type { Scene } from './scenes.js'

// Classes of the Sentinel-2 SCL map: cloud shadow, medium cloud, dense cloud and cirrus.
const HIDDEN = [3, 8, 9, 10]
/** With less than this covered, the newest pass is good enough. */
const ACCEPTABLE = 0.1
/** How many passes are compared. Each cloud map weighs very little. */
const COMPARED = 8
const MASK_RESOLUTION_M = 20

type Box = Parameters<typeof readWindow>[1]
type Source = Pick<Scene, 'maskUrl' | 'cloudCover'>

/** Share covered by clouds or shadows, from 0 to 1. Pixels without data do not count. */
export function hiddenShare({ data }: Pick<PixelWindow, 'data'>): number {
  let hidden = 0
  let valid = 0
  for (const value of data) {
    if (value === 0) continue
    valid++
    if (HIDDEN.includes(value)) hidden++
  }
  return valid === 0 ? 1 : hidden / valid
}

async function shareIn(scene: Source, box: Box, resolution: number): Promise<number> {
  if (scene.cloudCover < 1) return 0
  try {
    const window = await readWindow(await openRaster(scene.maskUrl), box, Math.max(MASK_RESOLUTION_M, resolution))
    return window ? hiddenShare(window) : 1
  } catch {
    // Without a cloud map, the estimate for the whole scene remains.
    return scene.cloudCover / 100
  }
}

/**
 * Puts first the newest pass that looks clear over the area. If none does, the
 * least covered one. The rest keep their order, from new to old.
 */
export async function clearestFirst<T extends Source>(scenes: T[], box: Box, resolution: number): Promise<T[]> {
  let best: { scene: T; share: number } | null = null
  for (const scene of scenes.slice(0, COMPARED)) {
    const share = await shareIn(scene, box, resolution)
    if (!best || share < best.share) best = { scene, share }
    if (share <= ACCEPTABLE) break
  }
  if (!best) return scenes
  const { scene: first } = best
  return [first, ...scenes.filter((scene) => scene !== first)]
}
