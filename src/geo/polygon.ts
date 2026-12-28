import type { LonLat } from './utm.js'

export type Footprint =
  | { type: 'Polygon'; coordinates: LonLat[][] }
  | { type: 'MultiPolygon'; coordinates: LonLat[][][] }

function insideRing(ring: LonLat[], lon: number, lat: number): boolean {
  let inside = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [x1, y1] = ring[i]!
    const [x2, y2] = ring[j]!
    if (y1 > lat !== y2 > lat && lon < ((x2 - x1) * (lat - y1)) / (y2 - y1) + x1) inside = !inside
  }
  return inside
}

export function contains(footprint: Footprint, [lon, lat]: LonLat): boolean {
  const polygons = footprint.type === 'Polygon' ? [footprint.coordinates] : footprint.coordinates
  return polygons.some(([outer, ...holes]) => {
    if (!outer || !insideRing(outer, lon, lat)) return false
    return !holes.some((hole) => insideRing(hole, lon, lat))
  })
}
