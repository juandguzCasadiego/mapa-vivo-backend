import type { CellSize } from './cell.js'
import { assertInRange, fromUtm, toUtm, zoneAt, type LonLat } from './utm.js'

export interface Bounds {
  west: number
  south: number
  east: number
  north: number
}

export interface GridLines {
  type: 'MultiLineString'
  coordinates: LonLat[][]
}

const MAX_LINES = 600

export class GridTooDenseError extends Error {
  constructor() {
    super('El área es muy grande para dibujar la cuadrícula. Acerca el mapa.')
    this.name = 'GridTooDenseError'
  }
}

/** Líneas de la cuadrícula UTM que cruzan el área, en la zona de su centro. */
export function gridLines(bounds: Bounds, size: CellSize): GridLines {
  const { west, south, east, north } = bounds
  assertInRange(west, south)
  assertInRange(east, north)
  const zone = zoneAt((west + east) / 2, (south + north) / 2)
  const corners = [
    toUtm(zone, west, south),
    toUtm(zone, east, south),
    toUtm(zone, east, north),
    toUtm(zone, west, north),
  ]
  const eastings = corners.map((c) => c[0])
  const northings = corners.map((c) => c[1])
  const x0 = Math.floor(Math.min(...eastings) / size)
  const x1 = Math.ceil(Math.max(...eastings) / size)
  const y0 = Math.floor(Math.min(...northings) / size)
  const y1 = Math.ceil(Math.max(...northings) / size)
  if (x1 - x0 + (y1 - y0) > MAX_LINES) throw new GridTooDenseError()

  const coordinates: LonLat[][] = []
  for (let x = x0; x <= x1; x++) {
    coordinates.push([fromUtm(zone, x * size, y0 * size), fromUtm(zone, x * size, y1 * size)])
  }
  for (let y = y0; y <= y1; y++) {
    coordinates.push([fromUtm(zone, x0 * size, y * size), fromUtm(zone, x1 * size, y * size)])
  }
  return { type: 'MultiLineString', coordinates }
}
