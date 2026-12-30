import { Readable } from 'node:stream'
import { expect, it } from 'vitest'
import { indexBuildings } from '../src/buildings.js'

const HEADER = 'id,lon,lat,departamento,area,vecino,selva,falsos,revisado,visto,muestra,fuente'

it('reparte los edificios por zona y separa la muestra', async () => {
  const found = await indexBuildings(
    Readable.from([
      HEADER,
      '1,-70.2,1.25,Vaupés,42,318,0.94,0.012,2026-12-27,2026-12-27,1,google',
      '2,-70.3,1.4,Vaupés,30,120,,,,,0,foto',
      '3,-75.5,6.2,Antioquia,30,120,0.5,0.4,2026-12-01,,0,google',
      '4,-75.5,6.3,Antioquia,30,120,0.5,0.4,2026-12-01,,0,microsoft',
      '5,-75.5,6.4,Antioquia,30,120,0.5,,,,1,microsoft',
    ]),
  )
  const first = [-70.2, 1.25, 0, 42, 318, 94, 0.012, '2026-12-27', '2026-12-27']
  expect(found.total).toBe(3)
  expect(found.sample).toEqual([first])
  expect(found.departments).toEqual([
    { name: 'Vaupés', count: 2, bounds: [-70.3, 1.25, -70.2, 1.4] },
    { name: 'Antioquia', count: 1, bounds: [-75.5, 6.2, -75.5, 6.2] },
  ])
  expect(JSON.parse(found.areas.get('-141/2')!.toString())).toEqual({
    rows: [first, [-70.3, 1.4, 0, 30, 120, null, null, null, null]],
  })
  expect(found.areas.size).toBe(2)
})

it('avisa si cambian las columnas', async () => {
  await expect(indexBuildings(Readable.from(['a,b', '1,2']))).rejects.toThrow('Columnas inesperadas')
})
