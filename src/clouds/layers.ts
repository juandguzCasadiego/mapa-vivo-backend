import { fetchText, UpstreamError } from '../lib/http.js'

const REFRESH_MS = 60_000

type Bounds = [west: number, south: number, east: number, north: number]

interface Satellite {
  id: string
  name: string
  maxZoom: number
  /** Recorta el borde del disco, donde la imagen sale muy deformada. */
  bounds: Bounds
  provider: Provider
  layer: string
}

/** Cada servicio publica sus horas y sus teselas a su manera. */
interface Provider {
  source: string
  attribution: string
  timesUrl: (layer: string, since: string) => string
  latest: (xml: string) => string | null
  tilesUrl: (layer: string, time: string) => string
}

const gibs = (level: number): Provider => {
  const root = 'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best'
  const matrix = `GoogleMapsCompatible_Level${level}`
  return {
    source: 'NASA GIBS',
    attribution: 'Nubes: NASA GIBS, NOAA, JMA',
    timesUrl: (layer, since) => `${root}/1.0.0/${layer}/default/${matrix}/all/${since}--.xml`,
    latest: latestTime,
    tilesUrl: (layer, time) => `${root}/${layer}/default/${time}/${matrix}/{z}/{y}/{x}.png`,
  }
}

const EUMETVIEW = 'https://view.eumetsat.int/geoserver'

const eumetsat: Provider = {
  source: 'EUMETSAT',
  attribution: 'Nubes: EUMETSAT',
  // La dirección propia de cada capa responde unos KB. La general pesa casi 300.
  timesUrl: (layer) => `${EUMETVIEW}/${layer.replace(':', '/')}/ows?service=WMS&version=1.3.0&request=GetCapabilities`,
  latest: defaultTime,
  tilesUrl: (layer, time) =>
    `${EUMETVIEW}/wms?service=WMS&version=1.3.0&request=GetMap&layers=${layer}&styles=&crs=EPSG:3857` +
    `&bbox={bbox-epsg-3857}&width=512&height=512&format=image/png&transparent=true&time=${time}`,
}

export const SATELLITES: Satellite[] = [
  {
    id: 'goes-west',
    name: 'GOES-West',
    provider: gibs(7),
    layer: 'GOES-West_ABI_GeoColor',
    maxZoom: 7,
    bounds: [-180, -68, -106, 68],
  },
  {
    id: 'goes-east',
    name: 'GOES-East',
    provider: gibs(7),
    layer: 'GOES-East_ABI_GeoColor',
    maxZoom: 7,
    bounds: [-106, -68, -30, 68],
  },
  {
    id: 'meteosat',
    name: 'Meteosat',
    provider: eumetsat,
    layer: 'mtg_fd:rgb_geocolour',
    maxZoom: 7,
    bounds: [-30, -68, 55, 68],
  },
  {
    id: 'meteosat-indico',
    name: 'Meteosat Indian Ocean',
    provider: eumetsat,
    layer: 'msg_iodc:ir108',
    maxZoom: 6,
    bounds: [55, -68, 90, 68],
  },
  {
    id: 'himawari',
    name: 'Himawari',
    provider: gibs(6),
    layer: 'Himawari_AHI_Band13_Clean_Infrared',
    maxZoom: 6,
    bounds: [90, -68, 180, 68],
  },
]

export interface CloudLayer {
  id: string
  name: string
  capturedAt: string
  tiles: string
  maxZoom: number
  bounds: Bounds
  attribution: string
}

/** Hora por defecto de una capa WMS, que es la última publicada. */
export function defaultTime(xml: string): string | null {
  const tag = /<Dimension\b[^>]*\bname="time"[^>]*>/.exec(xml)?.[0]
  return /\bdefault="(\d{4}-[^"]+)"/.exec(tag ?? '')?.[1] ?? null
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

async function readLayer({ id, name, provider, layer, maxZoom, bounds }: Satellite): Promise<CloudLayer> {
  const since = new Date(Date.now() - 24 * 3_600_000).toISOString().slice(0, 19) + 'Z'
  const capturedAt = provider.latest(await fetchText(provider.source, provider.timesUrl(layer, since)))
  if (!capturedAt) throw new UpstreamError(provider.source, `${name} has no images from the last 24 hours`)
  return {
    id,
    name,
    capturedAt,
    tiles: provider.tilesUrl(layer, capturedAt),
    maxZoom,
    bounds,
    attribution: provider.attribution,
  }
}

let cached: { at: number; layers: Promise<CloudLayer[]> } | null = null

async function readAll(): Promise<CloudLayer[]> {
  const results = await Promise.allSettled(SATELLITES.map(readLayer))
  const layers = results.flatMap((r) => (r.status === 'fulfilled' ? [r.value] : []))
  if (layers.length === 0) throw (results[0] as PromiseRejectedResult).reason
  return layers
}

/** Capas disponibles. Si falla un satélite, los demás siguen llegando. */
export function cloudLayers(): Promise<CloudLayer[]> {
  if (!cached || Date.now() - cached.at > REFRESH_MS) {
    const layers = readAll()
    cached = { at: Date.now(), layers }
    layers.catch(() => {
      cached = null
    })
  }
  return cached.layers
}
