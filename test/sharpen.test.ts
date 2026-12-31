import { expect, it } from 'vitest'
import { sharpenWindow } from '../src/sentinel/sharpen.js'

const windowOf = (values: number[], width: number) => ({
  data: Uint8Array.from(values.flatMap((v) => [v, v, v])),
  left: 0,
  top: 0,
  width,
  height: values.length / width,
  resolution: 10,
})

it('leaves a uniform area unchanged', () => {
  const source = windowOf(Array(9).fill(80), 3)
  expect(sharpenWindow(source).data).toEqual(source.data)
})

it('raises the contrast of a detail', () => {
  const sharp = sharpenWindow(windowOf([80, 80, 80, 80, 120, 80, 80, 80, 80], 3))
  expect(sharp.data[4 * 3]).toBe(144)
})

it('does not touch pixels next to areas without data', () => {
  const source = windowOf([0, 80, 80, 80, 120, 80, 80, 80, 80], 3)
  expect(sharpenWindow(source).data).toEqual(source.data)
})
