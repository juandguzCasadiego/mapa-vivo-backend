interface Job {
  start: () => void
  drop: () => void
  wanted: () => boolean
}

export class AbandonedError extends Error {
  constructor() {
    super('Nobody is waiting for this image anymore')
    this.name = 'AbandonedError'
  }
}

/**
 * Limita cuántas tareas corren a la vez. Atiende primero la más nueva, que es
 * lo que la persona está mirando, y descarta las que ya nadie espera.
 */
export class RecentFirstQueue {
  private waiting: Job[] = []
  private running = 0

  constructor(private readonly limit: number) {}

  run<T>(task: () => Promise<T>, wanted: () => boolean = () => true): Promise<T> {
    return new Promise<T>((resolve, reject) => {
      const start = () => {
        this.running++
        task()
          .then(resolve, reject)
          .finally(() => {
            this.running--
            this.next()
          })
      }
      this.waiting.push({ start, wanted, drop: () => reject(new AbandonedError()) })
      this.next()
    })
  }

  private next(): void {
    while (this.running < this.limit) {
      const job = this.waiting.pop()
      if (!job) return
      if (job.wanted()) job.start()
      else job.drop()
    }
  }
}
