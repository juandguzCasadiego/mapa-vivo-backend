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
 * Limits how many tasks run at once. Serves the newest first, which is what the
 * person is looking at, and drops those nobody is waiting for.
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
