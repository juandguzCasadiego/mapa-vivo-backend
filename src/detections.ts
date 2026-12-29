import { readFile } from 'node:fs/promises'

interface Collection {
  type: 'FeatureCollection'
  features: unknown[]
}

export interface Detections {
  summary: unknown
  detections: Collection
}

const file = (name: string) => new URL(`../data/${name}`, import.meta.url)

async function read(name: string): Promise<Detections> {
  const [summary, detections] = await Promise.all([
    readFile(file(`${name}-resumen.json`), 'utf8'),
    readFile(file(`${name}.geojson`), 'utf8'),
  ])
  return { summary: JSON.parse(summary) as unknown, detections: JSON.parse(detections) as Collection }
}

const cached = new Map<string, Promise<Detections>>()

/** Lo que dejó el último entrenamiento. Cambia solo al publicar una versión nueva. */
export function detected(name: 'caserios' | 'edificios'): Promise<Detections> {
  let found = cached.get(name)
  if (!found) cached.set(name, (found = read(name)))
  return found
}
