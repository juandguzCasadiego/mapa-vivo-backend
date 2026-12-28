import { openRaster, readWindow, type PixelWindow } from './raster.js'
import type { Scene } from './scenes.js'

// Clases del mapa SCL de Sentinel-2: sombra de nube, nube media, nube densa y cirros.
const HIDDEN = [3, 8, 9, 10]
/** Con menos que esto tapado, la pasada más nueva es suficiente. */
const ACCEPTABLE = 0.1
/** Cuántas pasadas se comparan. Cada mapa de nubes pesa muy poco. */
const COMPARED = 8
const MASK_RESOLUTION_M = 20

type Box = Parameters<typeof readWindow>[1]
type Source = Pick<Scene, 'maskUrl' | 'cloudCover'>

/** Parte tapada por nubes o sombras, de 0 a 1. Lo que no tiene dato no cuenta. */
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
    // Sin mapa de nubes queda la estimación de la escena completa.
    return scene.cloudCover / 100
  }
}

/**
 * Pone primero la pasada más nueva que se ve despejada en la zona. Si ninguna lo
 * está, la menos tapada. Las demás conservan su orden, de nueva a vieja.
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
