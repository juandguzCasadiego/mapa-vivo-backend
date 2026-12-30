import { readFile } from 'node:fs/promises'

export interface GroupIndex {
  total: number
  actualizado: string
  departamentos: string[]
  /** Zonas de medio grado con algún grupo, por ejemplo -143/9. */
  zonas: string[]
}

const file = (name: string) => new URL(`../data/grupos/${name}.json`, import.meta.url)

let index: Promise<GroupIndex> | null = null

export function groupIndex(): Promise<GroupIndex> {
  index ??= readFile(file('indice'), 'utf8').then((text) => JSON.parse(text) as GroupIndex)
  return index
}

/** Los grupos de una zona ya vienen escritos como JSON. */
export async function groupArea(x: number, y: number): Promise<string> {
  const { zonas } = await groupIndex()
  return zonas.includes(`${x}/${y}`) ? readFile(file(`${x}_${y}`), 'utf8') : '{"rows":[]}'
}
