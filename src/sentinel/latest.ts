import { contains } from '../geo/polygon.js'
import { squareAt } from '../geo/utm.js'
import { recentScenes, type Scene } from './scenes.js'

/** La escena más reciente que tiene datos en el punto, no solo en su cuadrado. */
export async function latestSceneAt(
  lon: number,
  lat: number,
  maxCloudCover: number,
): Promise<Omit<Scene, 'footprint' | 'maskUrl'> | null> {
  const scenes = await recentScenes(squareAt(lon, lat), maxCloudCover)
  const scene = scenes.find((s) => contains(s.footprint, [lon, lat]))
  if (!scene) return null
  const { id, capturedAt, cloudCover, satellite, imageUrl } = scene
  return { id, capturedAt, cloudCover, satellite, imageUrl }
}
