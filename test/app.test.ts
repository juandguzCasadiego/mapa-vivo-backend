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
