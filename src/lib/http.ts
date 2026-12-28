export class UpstreamError extends Error {
  constructor(source: string, detail: string) {
    super(`${source} no respondió: ${detail}`)
    this.name = 'UpstreamError'
  }
}

/** La fuente rechazó la consulta por exceso de uso. */
export class RateLimitError extends UpstreamError {
  constructor(
    source: string,
    readonly retryInMs: number,
  ) {
    super(source, 'HTTP 429')
    this.name = 'RateLimitError'
    if (retryInMs > 0) this.message = `${source} está saturado. Nuevo intento en ${Math.ceil(retryInMs / 1000)} segundos.`
  }
}

/** Retry-After puede venir en segundos o como fecha. */
export function retryAfterMs(header: string | null, now = Date.now()): number {
  if (!header) return 0
  const seconds = Number(header)
  const wait = Number.isFinite(seconds) ? seconds * 1000 : Date.parse(header) - now
  return Number.isFinite(wait) ? Math.max(0, wait) : 0
}

export async function fetchText(source: string, url: string, timeoutMs = 15_000): Promise<string> {
  let response: Response
  try {
    response = await fetch(url, { signal: AbortSignal.timeout(timeoutMs) })
  } catch (error) {
    throw new UpstreamError(source, error instanceof Error ? error.message : String(error))
  }
  if (response.status === 429) throw new RateLimitError(source, retryAfterMs(response.headers.get('retry-after')))
  if (!response.ok) throw new UpstreamError(source, `HTTP ${response.status}`)
  return response.text()
}

export async function fetchJson<T>(source: string, url: string, timeoutMs?: number): Promise<T> {
  const text = await fetchText(source, url, timeoutMs)
  try {
    return JSON.parse(text) as T
  } catch {
    throw new UpstreamError(source, 'la respuesta no es JSON')
  }
}
