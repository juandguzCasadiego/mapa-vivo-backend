import { fetchText, UpstreamError } from '../lib/http.js'

const GIBS = 'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best'
const SOURCE = 'NASA GIBS'
const REFRESH_MS = 60_000

interface Satellite {
  id: string
  name: string
  layer: string
  matrixSet: string
  maxZoom: number
  /** Recorta el borde del disco, donde la imagen sale muy deformada. */
  bounds: [west: number, south: number, east: number, north: number]
}

export const SATELLITES: Satellite[] = [
  {
    id: 'goes-west',
    name: 'GOES-West',
    layer: 'GOES-West_ABI_GeoColor',
    matrixSet: 'GoogleMapsCompatible_Level7',
    maxZoom: 7,
    bounds: [-180, -68, -106, 68],
  },
  {
    id: 'goes-east',
    name: 'GOES-East',
    layer: 'GOES-East_ABI_GeoColor',
    matrixSet: 'GoogleMapsCompatible_Level7',
    maxZoom: 7,
    bounds: [-106, -68, -15, 68],
  },
  {
    id: 'himawari',
    name: 'Himawari',
    layer: 'Himawari_AHI_Band13_Clean_Infrared',
    matrixSet: 'GoogleMapsCompatible_Level6',
    maxZoom: 6,
    bounds: [80, -68, 180, 68],
  },
]

export interface CloudLayer {
  id: string
  name: string
  capturedAt: string
  tiles: string
  maxZoom: number
  bounds: Satellite['bounds']
}

/** Último instante publicado. GIBS responde periodos como "inicio/fin/PT10M". */
export function latestTime(xml: string): string | null {
  const domain = /<Domain>([^<]+)<\/Domain>/.exec(xml)?.[1]
  if (!domain) return null
  const ends = domain.split(',').map((period) => {
    const parts = period.trim().split('/')
    return parts[1] ?? parts[0]!
  })
  return ends.sort().at(-1) ?? null
}
