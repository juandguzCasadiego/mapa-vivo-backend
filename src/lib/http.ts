export class UpstreamError extends Error {
  constructor(source: string, detail: string) {
    super(`${source} no respondió: ${detail}`)
    this.name = 'UpstreamError'
  }
}

export async function fetchText(source: string, url: string, timeoutMs = 15_000): Promise<string> {
  let response: Response
  try {
    response = await fetch(url, { signal: AbortSignal.timeout(timeoutMs) })
  } catch (error) {
    throw new UpstreamError(source, error instanceof Error ? error.message : String(error))
  }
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
