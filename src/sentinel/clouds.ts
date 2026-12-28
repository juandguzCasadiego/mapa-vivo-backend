import type { PixelWindow, Raster } from './raster.js'

// Clases del mapa SCL de Sentinel-2: sombra de nube, nube media, nube densa y cirros.
const HIDDEN = new Set([3, 8, 9, 10])
/** El borde de las nubes queda fuera de la clase, así que se mira también alrededor. */
const HALO_M = 60
const OFFSETS = [
  [0, 0],
  [HALO_M, 0],
  [-HALO_M, 0],
  [0, HALO_M],
  [0, -HALO_M],
] as const

/** Indica si una nube o su sombra tapa el punto. */
export function isHidden(
  mask: PixelWindow,
  raster: Pick<Raster, 'west' | 'north'>,
  easting: number,
  northing: number,
): boolean {
  for (const [dx, dy] of OFFSETS) {
    const column = Math.floor((easting + dx - raster.west) / mask.resolution) - mask.left
    const row = Math.floor((raster.north - northing - dy) / mask.resolution) - mask.top
    if (column < 0 || row < 0 || column >= mask.width || row >= mask.height) continue
    if (HIDDEN.has(mask.data[row * mask.width + column]!)) return true
  }
  return false
}
