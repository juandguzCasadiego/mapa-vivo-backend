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

## Qué tan en vivo es cada dato

| Dato | Fuente | Frecuencia | Detalle |
| --- | --- | --- | --- |
| Aviones | adsb.fi | 5 segundos | Posición exacta |
| Nubes | NASA GIBS (GOES-East, GOES-West, Himawari) | 10 minutos, con 20 a 60 de retraso | 1 a 2 km |
| Suelo | Sentinel-2 en AWS | Cada 3 a 5 días según el lugar | 10 m |

Ningún satélite público transmite video del suelo. Sentinel-2 es la imagen abierta más reciente a esta escala, y su píxel mide justo 100 m².
