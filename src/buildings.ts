import { readFile } from 'node:fs/promises'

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

export interface Buildings {
  summary: unknown
  departments: string[]
  rows: BuildingRow[]
}

const COLUMNS = 'id,lon,lat,departamento,area,vecino,selva,falsos,revisado,visto'
const file = (name: string) => new URL(`../data/${name}`, import.meta.url)

/** Los nombres de departamento no llevan comas, así que basta con separar por comas. */
export function parseBuildings(csv: string): Omit<Buildings, 'summary'> {
  const [header, ...lines] = csv.trim().split(/\r?\n/)
  if (header !== COLUMNS) throw new Error(`Columnas inesperadas en colombia.csv: ${header}`)
  const departments: string[] = []
  const number = (text: string) => (text === '' ? null : Number(text))
  const rows = lines.map((line): BuildingRow => {
    const [, lon, lat, department, area, neighbor, forest, chance, checked, seen] = line.split(',') as [
      string, string, string, string, string, string, string, string, string, string,
    ]
    let index = departments.indexOf(department)
    if (index < 0) index = departments.push(department) - 1
    const share = number(forest)
    return [
      Number(lon),
      Number(lat),
      index,
      Number(area),
      Number(neighbor),
      share === null ? null : Math.round(share * 100),
      number(chance),
      checked || null,
      seen || null,
    ]
  })
  return { departments, rows }
}

let cached: Promise<Buildings> | null = null

/** La revisión diaria publica una versión nueva, y con ella se reinicia el servidor. */
export function isolatedBuildings(): Promise<Buildings> {
  cached ??= Promise.all([readFile(file('colombia.csv'), 'utf8'), readFile(file('colombia-resumen.json'), 'utf8')]).then(
    ([csv, summary]) => ({ summary: JSON.parse(summary) as unknown, ...parseBuildings(csv) }),
  )
  return cached
}
