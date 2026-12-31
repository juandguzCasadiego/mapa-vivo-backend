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

let trends: Promise<unknown> | null = null

/** Serie, tendencia y rango probable de cada municipio con coca, por código del DANE. */
export function cocaTrends(): Promise<unknown> {
  trends ??= readFile(file('coca-tendencias.json'), 'utf8').then((text) => JSON.parse(text) as unknown)
  return trends
}

let associations: Promise<unknown> | null = null

/** Values of each municipality next to the typical ones with and without coca. Not causes. */
export function cocaAssociations(): Promise<unknown> {
  associations ??= readFile(file('coca-asociaciones.json'), 'utf8').then((text) => JSON.parse(text) as unknown)
  return associations
}

const cached = new Map<string, Promise<Detections>>()

/** Lo que dejó el último entrenamiento. Cambia solo al publicar una versión nueva. */
export function detected(name: 'caserios' | 'coca'): Promise<Detections> {
  let found = cached.get(name)
  if (!found) cached.set(name, (found = read(name)))
  return found
}
