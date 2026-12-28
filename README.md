# Mapa Vivo: backend

API que alimenta el mapa global. Reúne nubes, aviones e imágenes satelitales, y calcula la cuadrícula de hectáreas. No necesita claves ni base de datos.

## Uso

Requiere Node 22 o superior.

```bash
npm install
cp .env.example .env
npm run dev
```

Queda en `http://localhost:4000`.

## Rutas

| Ruta | Respuesta |
| --- | --- |
| `GET /api/health` | Estado del servicio |
| `GET /api/clouds` | Última imagen de cada satélite geoestacionario |
| `GET /api/cells?lon&lat&size` | Celda que contiene el punto y su última pasada. `size` es 100 (1 ha) o 10 (100 m²) |
| `GET /api/grid?west&south&east&north&size` | Líneas de la cuadrícula en GeoJSON |
| `GET /api/sentinel/:z/:x/:y` | Tesela WebP de Sentinel-2, zoom 11 a 15 |
| `WS /api/aircraft` | El cliente envía `{lon, lat, radiusNm}` y recibe los aviones de esa zona |
