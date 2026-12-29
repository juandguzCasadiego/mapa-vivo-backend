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

it.each([
  ['/api/settlements', 'settlements'],
  ['/api/buildings', 'buildings'],
])('%s no muestra nada en territorios protegidos', async (url, key) => {
  const response = await app.inject(url)
  expect(response.statusCode).toBe(200)
  const { features } = response.json()[key] as { features: { geometry: { coordinates: [number, number] } }[] }
  expect(features.length).toBeGreaterThan(0)
  // Río Puré, donde viven pueblos indígenas en aislamiento.
  const inside = features.filter(({ geometry: { coordinates: [lon, lat] } }) => lon > -71.3 && lon < -69.2 && lat > -3.2 && lat < -1)
  expect(inside).toEqual([])
})
