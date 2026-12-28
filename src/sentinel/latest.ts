import { contains } from '../geo/polygon.js'
import { squareAt, toUtm, zoneOfSquare } from '../geo/utm.js'
import { clearestFirst } from './clouds.js'
import { recentScenes, type Scene } from './scenes.js'

const HALF_M = 50

/** La pasada más reciente que se ve despejada en el punto. */
export async function latestSceneAt(
  lon: number,
  lat: number,
  maxCloudCover: number,
): Promise<Omit<Scene, 'footprint' | 'maskUrl'> | null> {
  const square = squareAt(lon, lat)
  const scenes = (await recentScenes(square, maxCloudCover)).filter((s) => contains(s.footprint, [lon, lat]))
  const [east, north] = toUtm(zoneOfSquare(square), lon, lat)
  const box = { west: east - HALF_M, east: east + HALF_M, south: north - HALF_M, north: north + HALF_M }
  const scene = (await clearestFirst(scenes, box, 20))[0]
  if (!scene) return null
  const { id, capturedAt, cloudCover, satellite, imageUrl } = scene
  return { id, capturedAt, cloudCover, satellite, imageUrl }
}
