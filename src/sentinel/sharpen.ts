import type { PixelWindow } from './raster.js'

const AMOUNT = 0.6

/**
 * Realza bordes comparando cada píxel con el promedio de sus ocho vecinos.
 * Se aplica antes de cortar en teselas para que no aparezcan costuras.
 */
export function sharpenWindow(source: PixelWindow): PixelWindow {
  const { data, width, height } = source
  const out = Uint8Array.from(data)
  const row = width * 3
  const isEmpty = (at: number) => data[at] === 0 && data[at + 1] === 0 && data[at + 2] === 0

  for (let y = 1; y < height - 1; y++) {
    for (let x = 1; x < width - 1; x++) {
      const at = y * row + x * 3
      const around = [at - row - 3, at - row, at - row + 3, at - 3, at + 3, at + row - 3, at + row, at + row + 3]
      if (isEmpty(at) || around.some(isEmpty)) continue
      for (let band = 0; band < 3; band++) {
        const value = data[at + band]!
        let sum = 0
        for (const other of around) sum += data[other + band]!
        // El mínimo es 1 porque el negro puro significa "sin dato".
        out[at + band] = Math.min(255, Math.max(1, Math.round(value + AMOUNT * (value - sum / 8))))
      }
    }
  }
  return { ...source, data: out }
}
