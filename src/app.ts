import cors from '@fastify/cors'
import websocket from '@fastify/websocket'
import Fastify, { type FastifyInstance } from 'fastify'
import { aircraftNear } from './aircraft/client.js'
import { AircraftHub, type View } from './aircraft/hub.js'
import { cloudLayers } from './clouds/layers.js'
import { config } from './config.js'
import { cellAt, type CellSize } from './geo/cell.js'
import { GridTooDenseError, gridLines, type Bounds } from './geo/grid.js'
import { OutOfRangeError } from './geo/utm.js'
import { UpstreamError } from './lib/http.js'
import { AbandonedError } from './lib/queue.js'
import { latestSceneAt } from './sentinel/latest.js'
import { AREA_DEGREES, buildingArea, isolatedBuildings } from './buildings.js'
import { cocaAssociations, cocaTrends, detected } from './detections.js'
import { groupArea, groupIndex } from './groups.js'
import { MAX_ZOOM, MIN_ZOOM, sentinelTile } from './sentinel/tile.js'

const lon = { type: 'number', minimum: -180, maximum: 180 }
const lat = { type: 'number', minimum: -90, maximum: 90 }
const size = { type: 'integer', enum: [10, 50, 100], default: 50 }
const area = {
  type: 'object',
  required: ['x', 'y'],
  properties: {
    x: { type: 'integer', minimum: -180 / AREA_DEGREES, maximum: 180 / AREA_DEGREES },
    y: { type: 'integer', minimum: -90 / AREA_DEGREES, maximum: 90 / AREA_DEGREES },
  },
}

function parseView(raw: string): View | null {
  try {
    const value = JSON.parse(raw) as Partial<View>
    const ok =
      Number.isFinite(value.lon) &&
      Number.isFinite(value.lat) &&
      Number.isFinite(value.radiusNm) &&
      Math.abs(value.lon!) <= 180 &&
      Math.abs(value.lat!) <= 90 &&
      value.radiusNm! > 0
    return ok ? { lon: value.lon!, lat: value.lat!, radiusNm: value.radiusNm! } : null
  } catch {
    return null
  }
}

export async function buildApp(options: { logger?: boolean } = {}): Promise<FastifyInstance> {
  const app = Fastify({ logger: options.logger ?? false })
  const hub = new AircraftHub(aircraftNear, config.aircraftIntervalMs)

  await app.register(cors, { origin: config.corsOrigins })
  await app.register(websocket, { options: { maxPayload: 1024 } })

  app.setErrorHandler((error, request, reply) => {
    if (error instanceof OutOfRangeError || error instanceof GridTooDenseError) {
      return reply.code(422).send({ message: error.message })
    }
    if (error instanceof AbandonedError) return reply.code(503).send({ message: error.message })
    if (error instanceof UpstreamError) {
      request.log.warn(error)
      return reply.code(502).send({ message: error.message })
    }
    const status = (error as { statusCode?: number }).statusCode ?? 500
    if (status < 500) return reply.code(status).send({ message: (error as Error).message })
    request.log.error(error)
    return reply.code(500).send({ message: 'Error interno del servidor' })
  })

  app.get('/api/health', () => ({ status: 'ok', aircraftZones: hub.activeZones }))

  app.get('/api/settlements', async (_request, reply) => {
    void reply.header('cache-control', 'public, max-age=3600')
    const { summary, detections } = await detected('caserios')
    return { summary, settlements: detections }
  })

  app.get('/api/buildings', async (_request, reply) => {
    void reply.header('cache-control', 'public, max-age=900')
    const { summary, total, departments, sample } = await isolatedBuildings()
    return { summary, total, areaDegrees: AREA_DEGREES, departments, rows: sample }
  })

  app.get<{ Params: { x: number; y: number } }>(
    '/api/buildings/:x/:y',
    { schema: { params: area } },
    async ({ params: { x, y } }, reply) =>
      reply
        .header('cache-control', 'public, max-age=900')
        .type('application/json; charset=utf-8')
        .send(await buildingArea(x, y)),
  )

  app.get('/api/coca', async (_request, reply) => {
    void reply.header('cache-control', 'public, max-age=3600')
    const { summary, detections } = await detected('coca')
    return { summary, municipalities: detections, trends: await cocaTrends(), associations: await cocaAssociations() }
  })

  app.get('/api/groups', async (_request, reply) => {
    void reply.header('cache-control', 'public, max-age=3600')
    return { areaDegrees: AREA_DEGREES, ...(await groupIndex()) }
  })

  app.get<{ Params: { x: number; y: number } }>(
    '/api/groups/:x/:y',
    { schema: { params: area } },
    async ({ params: { x, y } }, reply) =>
      reply
        .header('cache-control', 'public, max-age=3600')
        .type('application/json; charset=utf-8')
        .send(await groupArea(x, y)),
  )

  app.get('/api/clouds', async () => ({ layers: await cloudLayers() }))

  app.get<{ Querystring: { lon: number; lat: number; size: CellSize } }>(
    '/api/cells',
    { schema: { querystring: { type: 'object', required: ['lon', 'lat'], properties: { lon, lat, size } } } },
    async (request) => {
      const { lon, lat, size } = request.query
      const cell = cellAt(lon, lat, size)
      return { cell, scene: await latestSceneAt(cell.center[0], cell.center[1], config.maxCloudCover) }
    },
  )

  app.get<{ Querystring: Bounds & { size: CellSize } }>(
    '/api/grid',
    {
      schema: {
        querystring: {
          type: 'object',
          required: ['west', 'south', 'east', 'north'],
          properties: { west: lon, south: lat, east: lon, north: lat, size },
        },
      },
    },
    (request) => gridLines(request.query, request.query.size),
  )

  app.get<{ Params: { z: number; x: number; y: number } }>(
    '/api/sentinel/:z/:x/:y',
    {
      schema: {
        params: {
          type: 'object',
          properties: {
            z: { type: 'integer', minimum: MIN_ZOOM, maximum: MAX_ZOOM },
            x: { type: 'integer', minimum: 0 },
            y: { type: 'integer', minimum: 0 },
          },
        },
      },
    },
    async (request, reply) => {
      const { z, x, y } = request.params
      if (x >= 2 ** z || y >= 2 ** z) return reply.code(404).send({ message: 'La tesela no existe' })
      const image = await sentinelTile(z, x, y, config.maxCloudCover, () => !request.raw.socket.destroyed && !reply.raw.closed)
      return reply.type('image/webp').header('cache-control', 'public, max-age=1800').send(image)
    },
  )

  app.get('/api/aircraft', { websocket: true }, (socket) => {
    let leave = () => {}
    socket.on('message', (raw) => {
      const view = parseView(raw.toString())
      if (!view) {
        socket.send(JSON.stringify({ type: 'error', message: 'La vista enviada no es válida' }))
        return
      }
      leave()
      leave = hub.subscribe(view, (message) => {
        if (socket.readyState === socket.OPEN) socket.send(JSON.stringify(message))
      })
    })
    socket.on('close', () => leave())
  })

  return app
}
