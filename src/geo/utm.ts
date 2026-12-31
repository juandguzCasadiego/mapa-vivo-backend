import { createRequire } from 'node:module'
import proj4 from 'proj4'

// mgrs se publica como CommonJS sin exportaciones con nombre visibles para Node.
const { forward: toMgrs } = createRequire(import.meta.url)('mgrs') as typeof import('mgrs')

export type LonLat = [lon: number, lat: number]

export interface UtmZone {
  number: number
  south: boolean
}

// UTM solo cubre este rango. Los polos usan otra proyección (UPS).
export const MIN_LAT = -80
export const MAX_LAT = 84

export class OutOfRangeError extends Error {
  constructor() {
    super(`The grid covers latitudes between ${MIN_LAT} and ${MAX_LAT}`)
    this.name = 'OutOfRangeError'
  }
}

export function assertInRange(lon: number, lat: number): void {
  if (lat < MIN_LAT || lat >= MAX_LAT || lon < -180 || lon > 180) throw new OutOfRangeError()
}

/** Cuadrado MGRS de 100 km que contiene el punto, por ejemplo "18NWL". */
export function squareAt(lon: number, lat: number): string {
  assertInRange(lon, lat)
  return toMgrs([lon === 180 ? -180 : lon, lat], 0).padStart(5, '0')
}

/** La zona sale de MGRS para respetar las excepciones de Noruega y Svalbard. */
export function zoneAt(lon: number, lat: number): UtmZone {
  return zoneOfSquare(squareAt(lon, lat))
}

export function zoneOfSquare(square: string): UtmZone {
  return { number: Number(square.slice(0, 2)), south: square.charAt(2) < 'N' }
}

const converters = new Map<string, proj4.Converter>()

function converter(zone: UtmZone): proj4.Converter {
  const key = `${zone.number}${zone.south ? 'S' : 'N'}`
  let found = converters.get(key)
  if (!found) {
    found = proj4('WGS84', `+proj=utm +zone=${zone.number} ${zone.south ? '+south ' : ''}+datum=WGS84 +units=m +no_defs`)
    converters.set(key, found)
  }
  return found
}

export function toUtm(zone: UtmZone, lon: number, lat: number): [easting: number, northing: number] {
  return converter(zone).forward([lon, lat]) as [number, number]
}

export function fromUtm(zone: UtmZone, easting: number, northing: number): LonLat {
  return converter(zone).inverse([easting, northing]) as LonLat
}
