import { readFile } from 'node:fs/promises'

interface Collection {
  type: 'FeatureCollection'
  features: unknown[]
}

export interface Settlements {
  summary: unknown
  settlements: Collection
}

const file = (name: string) => new URL(`../data/${name}`, import.meta.url)

async function read(): Promise<Settlements> {
  const [summary, settlements] = await Promise.all([
    readFile(file('caserios-resumen.json'), 'utf8'),
    readFile(file('caserios.geojson'), 'utf8'),
  ])
  return { summary: JSON.parse(summary) as unknown, settlements: JSON.parse(settlements) as Collection }
}

let cached: Promise<Settlements> | null = null

/** Focos que dejó el último entrenamiento. Cambian solo al publicar una versión nueva. */
export function detectedSettlements(): Promise<Settlements> {
  cached ??= read()
  return cached
}
