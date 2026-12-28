import { fromUtm, squareAt, toUtm, zoneOfSquare, type LonLat } from './utm.js'

/** Lado de la celda en metros: 100 m es una hectárea, 10 m son 100 m². */
export const CELL_SIZES = [100, 10] as const
export type CellSize = (typeof CELL_SIZES)[number]

export interface Cell {
  id: string
  size: CellSize
  areaM2: number
  center: LonLat
  polygon: LonLat[]
}

export function cellAt(lon: number, lat: number, size: CellSize): Cell {
  const square = squareAt(lon, lat)
  const zone = zoneOfSquare(square)
  const [easting, northing] = toUtm(zone, lon, lat)
  const west = Math.floor(easting / size) * size
  const south = Math.floor(northing / size) * size
  const corner = (dx: number, dy: number) => fromUtm(zone, west + dx * size, south + dy * size)

  const digits = size === 100 ? 3 : 4
  const code = (value: number) => String(Math.floor((value % 100_000) / size)).padStart(digits, '0')

  return {
    id: `${square}${code(west)}${code(south)}`,
    size,
    areaM2: size * size,
    center: corner(0.5, 0.5),
    polygon: [corner(0, 0), corner(1, 0), corner(1, 1), corner(0, 1), corner(0, 0)],
  }
}
