import { fromUtm, squareAt, toUtm, zoneOfSquare, type LonLat } from './utm.js'

/** Cell side in meters: 100 m is a hectare, 50 m a quarter of a hectare and 10 m is 100 m². */
export const CELL_SIZES = [100, 50, 10] as const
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

  // MGRS has no code for 50 m: the one of its hectare is used, plus the quadrant.
  const step = size === 10 ? 10 : 100
  const digits = size === 10 ? 4 : 3
  const code = (value: number) => String(Math.floor((value % 100_000) / step)).padStart(digits, '0')
  const quadrant = size === 50 ? `-${south % 100 === 0 ? 'S' : 'N'}${west % 100 === 0 ? 'O' : 'E'}` : ''

  return {
    id: `${square}${code(west)}${code(south)}${quadrant}`,
    size,
    areaM2: size * size,
    center: corner(0.5, 0.5),
    polygon: [corner(0, 0), corner(1, 0), corner(1, 1), corner(0, 1), corner(0, 0)],
  }
}
