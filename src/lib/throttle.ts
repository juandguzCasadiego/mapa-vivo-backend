/** Ejecuta tareas de una en una, dejando al menos `gapMs` entre el inicio de cada una. */
export function createThrottle(gapMs: number): <T>(task: () => Promise<T>) => Promise<T> {
  let tail: Promise<unknown> = Promise.resolve()
  let lastStart = -Infinity
  return (task) => {
    const run = tail.then(async () => {
      const wait = lastStart + gapMs - Date.now()
      if (wait > 0) await new Promise((resolve) => setTimeout(resolve, wait))
      lastStart = Date.now()
      return task()
    })
    tail = run.catch(() => {})
    return run
  }
}
