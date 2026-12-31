function number(name: string, fallback: number, min: number, max: number): number {
  const raw = process.env[name]
  if (raw === undefined || raw === '') return fallback
  const value = Number(raw)
  if (!Number.isFinite(value) || value < min || value > max) {
    throw new Error(`${name} must be a number between ${min} and ${max}`)
  }
  return value
}

export const config = {
  port: number('PORT', 4000, 1, 65535),
  host: process.env.HOST ?? '0.0.0.0',
  corsOrigins: (process.env.CORS_ORIGINS ?? 'http://localhost:5173').split(',').map((o) => o.trim()),
  maxCloudCover: number('MAX_CLOUD_COVER', 80, 0, 100),
  aircraftIntervalMs: number('AIRCRAFT_INTERVAL_SECONDS', 10, 2, 300) * 1000,
}
