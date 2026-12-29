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
| `GET /api/cells?lon&lat&size` | Celda que contiene el punto y su última pasada. `size` es 100 (1 ha), 50 (2.500 m², por defecto) o 10 (100 m²) |
| `GET /api/grid?west&south&east&north&size` | Líneas de la cuadrícula en GeoJSON |
| `GET /api/sentinel/:z/:x/:y` | Tesela WebP de Sentinel-2, zoom 11 a 15 |
| `WS /api/aircraft` | El cliente envía `{lon, lat, radiusNm}` y recibe los aviones de esa zona |

## Qué tan en vivo es cada dato

| Dato | Fuente | Frecuencia | Detalle |
| --- | --- | --- | --- |
| Aviones | adsb.fi | 10 segundos | Posición exacta |
| Nubes de América, Asia oriental y Oceanía | NASA GIBS (GOES-East, GOES-West, Himawari) | 10 minutos, con 20 a 60 de retraso | 1 a 2 km |
| Nubes de Europa, África y Oriente Medio | EUMETSAT (Meteosat) | 10 minutos | 1 a 2 km |
| Nubes de Asia central e Índico | EUMETSAT (Meteosat, infrarrojo) | 15 minutos | 3 km |
| Suelo | Sentinel-2 en AWS, con el catálogo Earth Search | Cada 3 a 5 días según el lugar | 10 m |

Ningún satélite público transmite video del suelo. Sentinel-2 es la imagen abierta más reciente a esta escala, y su píxel mide justo 100 m². Las teselas se interpolan y se realzan para que se vean mejor, pero no contienen más detalle que ese.

## Límites

- Las nubes llegan hasta los 68° de latitud. Más cerca de los polos la imagen geoestacionaria sale deformada.
- La cuadrícula va de 80° S a 84° N, el alcance de UTM.
- Se descartan escenas con más nubes que `MAX_CLOUD_COVER`. Entre las demás se elige, para cada tesela, la más nueva que esté despejada justo ahí.
- En zonas muy nubladas ninguna pasada reciente está limpia y se muestra la menos tapada. Dos teselas vecinas pueden tener fechas distintas.
- Se dibujan dos teselas a la vez, primero las más recientes, para no agotar servidores pequeños.
- La primera carga de una zona tarda entre 3 y 12 segundos. Después sale de memoria.
- adsb.fi es para uso personal no comercial y permite una consulta por segundo. Con muchas zonas activas, cada una se actualiza más lento. Si responde 429, la API espera entre 30 segundos y 5 minutos antes de volver a consultar y conserva el último lote.

## Publicar

`render.yaml` describe el servicio para [Render](https://render.com). En New > Blueprint se elige este repositorio y se confirma. El plan gratuito se apaga tras un rato sin visitas, así que la primera carga puede tardar cerca de un minuto. `CORS_ORIGINS` debe incluir la dirección del frontend.

## Caseríos detectados

`ml/` entrena cuatro modelos para buscar caseríos en zonas rurales: regresión logística, bosque aleatorio, árboles potenciados y una red convolucional. Usa imágenes Sentinel-2 del año en curso y aprende de los edificios de [Google Open Buildings](https://sites.research.google/open-buildings/) (CC BY 4.0). Una celda de 160 m cuenta como caserío desde 4 edificios.

- Cada zona se predice con modelos que nunca la vieron. `data/caserios-resumen.json` tiene la precisión y la cobertura de cada modelo y de cada zona.
- Un foco exige el acuerdo de al menos 3 modelos. Los que no tienen edificios conocidos cerca son sospechas, y se quitan de las zonas con menos de 60 % de precisión.
- Los edificios de referencia también vienen de un modelo y son de 2023, así que la medida es aproximada.
- Los territorios de pueblos indígenas en aislamiento están excluidos en `ml/zonas.py`, y el programa se detiene si una zona los toca. No los quites.

Los resultados salen en `GET /api/settlements`.

### Edificios solos

`ml/edificios.py` busca edificios sin ningún otro a menos de 100 m. La ubicación viene de Google Open Buildings (2023), porque en Sentinel-2 una casa ocupa uno o dos píxeles. Los modelos solo indican si en ese punto hay una señal en las imágenes de este año:

- **alta**: solo 2 de cada 100 terrenos vacíos se ven así.
- **media**: hasta 15 de cada 100.
- **baja**: no se distingue de un terreno vacío. El edificio puede seguir ahí, tapado por árboles o demasiado pequeño.

Los resultados salen en `GET /api/buildings`.

Para repetir cualquiera de los dos: Actions > Caseríos > Run workflow.

## Organización

```
src/geo        UTM, celdas y cuadrícula
src/sentinel   búsqueda de escenas, lectura de imágenes y teselas
src/clouds     capas de nubes
src/aircraft   consulta de aviones y reparto por WebSocket
```

## Ramas

`main` tiene lo publicado y `developer` lo que está en curso. Cada función sale de `developer` en una rama `feature/nombre` y vuelve con un merge.
