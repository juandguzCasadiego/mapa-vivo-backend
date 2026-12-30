import { createReadStream } from 'node:fs'
import { mkdir, readFile, rm, writeFile } from 'node:fs/promises'
import { createInterface } from 'node:readline'
import { setImmediate as nextTurn } from 'node:timers/promises'

/** Un edificio en una lista corta, porque son miles y viajan en cada visita. */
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
  /** Muestra repartida por todo el país, para ver de lejos. */
  sample: BuildingRow[]
  /** Todos los edificios de cada cuadro de medio grado, ya escritos como JSON. */
  areas: Map<string, Buffer>
}

export const AREA_DEGREES = 0.5
const COLUMNS = 'id,lon,lat,departamento,area,vecino,selva,falsos,revisado,visto,muestra,fuente'
/**
 * Microsoft ve casas que Google no tiene, pero también confunde árboles y rocas.
 * Las suyas solo salen si el satélite muestra algo raro para un terreno vacío.
 */
const MAX_CHANCE = 0.15
const ROWS_PER_TURN = 2000
const file = (name: string) => new URL(`../data/${name}`, import.meta.url)

export function areaKey(lon: number, lat: number): string {
  return `${Math.floor(lon / AREA_DEGREES)}/${Math.floor(lat / AREA_DEGREES)}`
}

/** Los nombres de departamento no llevan comas, así que basta con separar por comas. */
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
      if (line !== COLUMNS) throw new Error(`Columnas inesperadas en colombia.csv: ${line}`)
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
    // Son cientos de miles de filas: hay que dejar responder a los demás.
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
  // Se abre al final: las líneas que llegan antes de recorrerlas se pierden.
  const lines = createInterface({ input: createReadStream(file('colombia.csv')), crlfDelay: Infinity })
  const { areas, ...rest } = await indexBuildings(lines)
  return { index: { summary, ...rest }, area: (key) => Promise.resolve(areas.get(key) ?? EMPTY) }
}

/** Reparte la tabla en archivos al compilar. Leerla al arrancar toma más de 20 segundos en Render. */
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
  // Si los datos cambiaron después de compilar, los archivos ya no sirven.
  if (index.summary.actualizado !== (await readSummary()).actualizado) return null
  const known = new Set(keys)
  return { index, area: (key) => (known.has(key) ? readFile(areaFile(key)) : Promise.resolve(EMPTY)) }
}

let cached: Promise<Source> | null = null

/** La revisión diaria publica una versión nueva, y con ella se reinicia el servidor. */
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
