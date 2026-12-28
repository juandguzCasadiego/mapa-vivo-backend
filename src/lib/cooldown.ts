/** Pausa creciente tras cada rechazo por exceso de consultas. Un éxito la reinicia. */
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

  /** Usa la espera que pide el servicio si es mayor que la propia. */
  start(requestedMs = 0): void {
    this.until = Date.now() + Math.max(this.next, requestedMs)
    this.next = Math.min(this.next * 2, this.maxMs)
  }

  reset(): void {
    this.next = this.firstMs
  }
}
