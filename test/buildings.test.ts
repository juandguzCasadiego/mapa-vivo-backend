import { expect, it } from 'vitest'
import { parseBuildings } from '../src/buildings.js'

const HEADER = 'id,lon,lat,departamento,area,vecino,selva,falsos,revisado,visto'

it('convierte la tabla en filas cortas', () => {
  const csv = `${HEADER}\n1,-70.2,1.25,Vaupés,42,318,0.94,0.012,2026-12-27,2026-12-27\n2,-75.5,6.2,Antioquia,30,120,,,,\n`
  expect(parseBuildings(csv)).toEqual({
    departments: ['Vaupés', 'Antioquia'],
    rows: [
      [-70.2, 1.25, 0, 42, 318, 94, 0.012, '2026-12-27', '2026-12-27'],
      [-75.5, 6.2, 1, 30, 120, null, null, null, null],
    ],
  })
})

it('avisa si cambian las columnas', () => {
  expect(() => parseBuildings('a,b\n1,2')).toThrow('Columnas inesperadas')
})
