import type { FastifyInstance } from 'fastify'
import { afterAll, beforeAll, expect, it } from 'vitest'
import { buildApp } from '../src/app.js'

let app: FastifyInstance
beforeAll(async () => {
  app = await buildApp()
})
afterAll(() => app.close())

it('responde el estado', async () => {
  expect((await app.inject('/api/health')).json()).toEqual({ status: 'ok', aircraftZones: 0 })
})

it('valida los parámetros', async () => {
  expect((await app.inject('/api/cells?lon=200&lat=4')).statusCode).toBe(400)
  expect((await app.inject('/api/cells?lon=-74&lat=4&size=30')).statusCode).toBe(400)
  expect((await app.inject('/api/cells?lon=0&lat=88')).statusCode).toBe(422)
  expect((await app.inject('/api/sentinel/10/1/1')).statusCode).toBe(400)
  expect((await app.inject('/api/sentinel/11/5000/1')).statusCode).toBe(404)
})

it('entrega la cuadrícula', async () => {
  const response = await app.inject('/api/grid?west=-74.075&south=4.708&east=-74.07&north=4.713&size=100')
  expect(response.json().type).toBe('MultiLineString')
})

const inRioPure = (lon: number, lat: number) => lon > -71.3 && lon < -69.2 && lat > -3.2 && lat < -1

it('no muestra caseríos donde viven pueblos indígenas en aislamiento', async () => {
  const response = await app.inject('/api/settlements')
  expect(response.statusCode).toBe(200)
  const { features } = response.json().settlements as { features: { geometry: { coordinates: [number, number] } }[] }
  expect(features.length).toBeGreaterThan(0)
  expect(features.filter((f) => inRioPure(...f.geometry.coordinates))).toEqual([])
})

it('entrega una muestra del país y todos los edificios de cada zona', async () => {
  const response = await app.inject('/api/buildings')
  expect(response.statusCode).toBe(200)
  const { total, departments, rows } = response.json() as { total: number; departments: { name: string; count: number }[]; rows: [number, number, number][] }
  expect(departments.length).toBeGreaterThanOrEqual(30)
  expect(departments.reduce((sum, d) => sum + d.count, 0)).toBe(total)
  expect(rows.every(([, , department]) => departments[department] !== undefined)).toBe(true)
  const [lon, lat] = rows[0]!
  const area = await app.inject(`/api/buildings/${Math.floor(lon / 0.5)}/${Math.floor(lat / 0.5)}`)
  expect(area.headers['content-type']).toContain('application/json')
  expect((area.json() as { rows: number[][] }).rows).toContainEqual(rows[0])
})

it('entrega la coca por municipio, sin ningún punto', async () => {
  const { summary, municipalities } = (await app.inject('/api/coca')).json() as {
    summary: { ano: number; hectareas: number; municipios: number }
    municipalities: { features: { properties: { municipio: string; hectareas: number }; geometry: { type: string } }[] }
  }
  const { features } = municipalities
  expect(summary.ano).toBeGreaterThanOrEqual(2024)
  const sum = features.reduce((total, f) => total + f.properties.hectareas, 0)
  expect(Math.abs(sum / summary.hectareas - 1)).toBeLessThan(0.01)
  expect(features.filter((f) => f.properties.hectareas > 0).length).toBe(summary.municipios)
  // El dato vale para el municipio entero, así que solo salen áreas.
  expect(features.every((f) => f.geometry.type.endsWith('Polygon'))).toBe(true)
  expect(features.some((f) => /Tumaco/.test(f.properties.municipio))).toBe(true)
})

it('acompaña cada municipio con su historia y un rango, nunca con un punto', async () => {
  const { municipalities, trends } = (await app.inject('/api/coca')).json() as {
    municipalities: { features: { properties: { codigo: string; hectareas: number } }[] }
    trends: { resumen: { modelo: string; errores: Record<string, number> }; municipios: Record<string, { serie: number[]; rango: [number, number] }> }
  }
  // El modelo publicado no puede ser peor que suponer que todo sigue igual.
  const { modelo, errores } = trends.resumen
  expect(errores[modelo]).toBeLessThanOrEqual(errores['Igual al año anterior']!)
  for (const { properties } of municipalities.features.filter((f) => f.properties.hectareas >= 1)) {
    const { serie, rango } = trends.municipios[properties.codigo]!
    expect(serie).toHaveLength(24)
    // Los dos archivos redondean por su lado.
    expect(Math.abs(serie.at(-1)! - properties.hectareas)).toBeLessThan(0.11)
    expect(rango[0]).toBeLessThanOrEqual(rango[1])
  }
})

it('compares every coca municipality with the typical ones', async () => {
  const { municipalities, associations } = (await app.inject('/api/coca')).json() as {
    municipalities: { features: { properties: { codigo: string } }[] }
    associations: { factores: { clave: string; con_coca: number; sin_coca: number }[]; municipios: Record<string, (number | null)[]> }
  }
  const road = associations.factores.find((f) => f.clave === 'via')!
  expect(road.con_coca).toBeGreaterThan(road.sin_coca)
  for (const { properties } of municipalities.features) {
    expect(associations.municipios[properties.codigo]).toHaveLength(associations.factores.length)
  }
})

it('entrega los grupos pequeños por zona', async () => {
  const index = (await app.inject('/api/groups')).json() as { total: number; departamentos: string[]; zonas: string[] }
  expect(index.departamentos.length).toBeGreaterThanOrEqual(30)
  let total = 0
  for (const zone of index.zonas) {
    const { rows } = (await app.inject(`/api/groups/${zone}`)).json() as { rows: [number, number, number, number, number][] }
    total += rows.length
    expect(rows.every(([lon, lat, department, roofs]) => !inRioPure(lon, lat) && !!index.departamentos[department] && roofs >= 2 && roofs <= 20)).toBe(true)
  }
  expect(total).toBe(index.total)
  expect((await app.inject('/api/groups/0/0')).json()).toEqual({ rows: [] })
  expect((await app.inject('/api/groups/900/0')).statusCode).toBe(400)
})

it('incluye Cayo Bolívar, que solo se conoce por una foto', async () => {
  const { rows } = (await app.inject('/api/groups/-163/24')).json() as { rows: unknown[][] }
  expect(rows).toContainEqual([-81.47443, 12.40001, expect.any(Number), 3, null, '2021-04-11'])
})

it('no entrega edificios donde viven pueblos indígenas en aislamiento', async () => {
  for (let x = -143; x < -138; x++) {
    for (let y = -7; y < -2; y++) {
      const { rows } = (await app.inject(`/api/buildings/${x}/${y}`)).json() as { rows: [number, number][] }
      expect(rows.filter(([lon, lat]) => inRioPure(lon, lat))).toEqual([])
    }
  }
  expect((await app.inject('/api/buildings/0/0')).json()).toEqual({ rows: [] })
  expect((await app.inject('/api/buildings/900/0')).statusCode).toBe(400)
})
