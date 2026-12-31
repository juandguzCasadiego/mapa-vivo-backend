/** Growing pause after each rejection for too many requests. A success resets it. */
export class Cooldown {
  private until = 0
  private next: number

  constructor(
    private readonly firstMs: number,
    private readonly maxMs: number,
  ) {
    this.next = firstMs
  }

  get remainingMs(): number {
    return Math.max(0, this.until - Date.now())
  }

  /** Uses the wait requested by the service if it is longer than its own. */
  start(requestedMs = 0): void {
    this.until = Date.now() + Math.max(this.next, requestedMs)
    this.next = Math.min(this.next * 2, this.maxMs)
  }

  reset(): void {
    this.next = this.firstMs
  }
}
