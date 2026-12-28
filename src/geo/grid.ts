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
