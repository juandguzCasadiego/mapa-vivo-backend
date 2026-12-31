import { createReadStream } from 'node:fs'
import { mkdir, readFile, rm, writeFile } from 'node:fs/promises'
import { createInterface } from 'node:readline'
import { setImmediate as nextTurn } from 'node:timers/promises'

/** A building as a short list, because there are thousands and they travel on every visit. */
export type BuildingRow = [
  lon: number,
  lat: number,
  department: number,
  areaM2: number,
  neighborM: number,
  forestPercent: number | null,
  chanceOfEmpty: number | null,
  checked: string | null,
  seen: string | null,
]

export interface Department {
  name: string
  count: number
  bounds: [west: number, south: number, east: number, north: number]
}

export interface Buildings {
  total: number
  departments: Department[]
  /** Sample spread over the whole country, for the far view. */
  sample: BuildingRow[]
  /** Every building of each half-degree square, already written as JSON. */
  areas: Map<string, Buffer>
}

export const AREA_DEGREES = 0.5
const COLUMNS = 'id,lon,lat,departamento,area,vecino,selva,falsos,revisado,visto,muestra,fuente'
/**
 * Microsoft sees houses that Google lacks, but it also mistakes trees and rocks.
 * Its houses only show if the satellite sees something unusual for empty land.
 */
const MAX_CHANCE = 0.15
const ROWS_PER_TURN = 2000
const file = (name: string) => new URL(`../data/${name}`, import.meta.url)

export function areaKey(lon: number, lat: number): string {
  return `${Math.floor(lon / AREA_DEGREES)}/${Math.floor(lat / AREA_DEGREES)}`
}

/** Department names have no commas, so splitting by commas is enough. */
export async function indexBuildings(lines: AsyncIterable<string>): Promise<Buildings> {
  const departments: Department[] = []
  const position = new Map<string, number>()
  const sample: BuildingRow[] = []
  const parts = new Map<string, string[]>()
  const number = (text: string) => (text === '' ? null : Number(text))
  let total = -1
  let hidden = 0
  for await (const line of lines) {
    if (total++ < 0) {
      if (line !== COLUMNS) throw new Error(`Unexpected columns in colombia.csv: ${line}`)
      continue
    }
    if (line === '') continue
    const [, lonText, latText, name, area, neighbor, forest, chance, checked, seen, inSample, source] = line.split(',') as [
      string, string, string, string, string, string, string, string, string, string, string, string,
    ]
    if (source === 'microsoft' && (chance === '' || Number(chance) > MAX_CHANCE)) {
      hidden++
      continue
    }
    const lon = Number(lonText)
    const lat = Number(latText)
    let index = position.get(name)
    if (index === undefined) {
      index = departments.push({ name, count: 0, bounds: [lon, lat, lon, lat] }) - 1
      position.set(name, index)
    }
    const department = departments[index]!
    const [west, south, east, north] = department.bounds
    department.count++
    department.bounds = [Math.min(west, lon), Math.min(south, lat), Math.max(east, lon), Math.max(north, lat)]
    const share = number(forest)
    const row: BuildingRow = [
      lon,
      lat,
      index,
      Number(area),
      Number(neighbor),
      share === null ? null : Math.round(share * 100),
      number(chance),
      checked || null,
      seen || null,
    ]
    if (inSample === '1') sample.push(row)
    const key = areaKey(lon, lat)
    const list = parts.get(key)
    if (list) list.push(JSON.stringify(row))
    else parts.set(key, [JSON.stringify(row)])
    // There are hundreds of thousands of rows: others must get a turn to respond.
    if (total % ROWS_PER_TURN === 0) await nextTurn()
  }
  const areas = new Map<string, Buffer>()
  for (const [key, rows] of parts) areas.set(key, Buffer.from(`{"rows":[${rows.join(',')}]}`))
  return { total: total - hidden, departments, sample, areas }
}

type Summary = { actualizado: string }
export type BuildingIndex = Omit<Buildings, 'areas'> & { summary: Summary }
interface Source {
  index: BuildingIndex
  area: (key: string) => Promise<string | Buffer>
}

const EMPTY = '{"rows":[]}'
const READY = new URL('../dist/edificios/', import.meta.url)
const areaFile = (key: string) => new URL(`${key.replace('/', '_')}.json`, READY)

async function readSummary(): Promise<Summary> {
  return JSON.parse(await readFile(file('colombia-resumen.json'), 'utf8')) as Summary
}

async function readTable(): Promise<Source> {
  const summary = await readSummary()
  // Opened last: lines that arrive before the loop starts are lost.
  const lines = createInterface({ input: createReadStream(file('colombia.csv')), crlfDelay: Infinity })
  const { areas, ...rest } = await indexBuildings(lines)
  return { index: { summary, ...rest }, area: (key) => Promise.resolve(areas.get(key) ?? EMPTY) }
}

/** Splits the table into files at build time. Reading it at startup takes over 20 seconds on Render. */
export async function prepareBuildings(): Promise<number> {
  const { areas, ...rest } = await indexBuildings(
    createInterface({ input: createReadStream(file('colombia.csv')), crlfDelay: Infinity }),
  )
  await rm(READY, { recursive: true, force: true })
  await mkdir(READY, { recursive: true })
  for (const [key, rows] of areas) await writeFile(areaFile(key), rows)
  const index: BuildingIndex = { summary: await readSummary(), ...rest }
  await writeFile(new URL('indice.json', READY), JSON.stringify({ index, keys: [...areas.keys()] }))
  return areas.size
}

async function readPrepared(): Promise<Source | null> {
  const text = await readFile(new URL('indice.json', READY), 'utf8').catch(() => null)
  if (text === null) return null
  const { index, keys } = JSON.parse(text) as { index: BuildingIndex; keys: string[] }
  // If the data changed after the build, the files are no longer valid.
  if (index.summary.actualizado !== (await readSummary()).actualizado) return null
  const known = new Set(keys)
  return { index, area: (key) => (known.has(key) ? readFile(areaFile(key)) : Promise.resolve(EMPTY)) }
}

let cached: Promise<Source> | null = null

/** The daily check publishes a new version, which restarts the server. */
function source(): Promise<Source> {
  cached ??= readPrepared().then((ready) => ready ?? readTable())
  return cached
}

export async function isolatedBuildings(): Promise<BuildingIndex> {
  return (await source()).index
}

export async function buildingArea(x: number, y: number): Promise<string | Buffer> {
  return (await source()).area(`${x}/${y}`)
}
