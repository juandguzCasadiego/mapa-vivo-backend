import type { PixelWindow } from './raster.js'

// Clases del mapa SCL de Sentinel-2: sombra de nube, nube media, nube densa y cirros.
const HIDDEN = [3, 8, 9, 10]
/** El borde de las nubes queda fuera de la clase, así que se tapa también alrededor. */
const HALO_M = 60

/** Marca con 1 lo que tapa una nube o su sombra, incluido el borde. */
export function hiddenMask(source: PixelWindow): PixelWindow {
  const { data, width, height } = source
  const reach = Math.max(1, Math.round(HALO_M / source.resolution))
  const out = new Uint8Array(data.length)
  for (let row = 0; row < height; row++) {
    for (let column = 0; column < width; column++) {
      if (!HIDDEN.includes(data[row * width + column]!)) continue
      for (let y = Math.max(0, row - reach); y <= Math.min(height - 1, row + reach); y++) {
        out.fill(1, y * width + Math.max(0, column - reach), y * width + Math.min(width, column + reach + 1))
      }
    }
  }
  return { ...source, data: out }
}
