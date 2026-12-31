import { expect, it } from 'vitest'
import { AbandonedError, RecentFirstQueue } from '../src/lib/queue.js'

it('respects the limit and serves the newest first', async () => {
  const queue = new RecentFirstQueue(1)
  const order: number[] = []
  let active = 0
  const task = (id: number) => async () => {
    expect(++active).toBe(1)
    await new Promise((resolve) => setTimeout(resolve, 1))
    order.push(id)
    active--
  }
  await Promise.all([1, 2, 3].map((id) => queue.run(task(id))))
  expect(order).toEqual([1, 3, 2])
})

it('drops what nobody is waiting for and goes on after a failure', async () => {
  const queue = new RecentFirstQueue(1)
  const failed = queue.run(() => Promise.reject(new Error('down')))
  const last = queue.run(async () => 'ok')
  const dropped = queue.run(async () => 'no', () => false)
  await expect(failed).rejects.toThrow('down')
  await expect(dropped).rejects.toBeInstanceOf(AbandonedError)
  await expect(last).resolves.toBe('ok')
})
