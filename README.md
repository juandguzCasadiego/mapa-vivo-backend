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

### Edificios solos en cada departamento

`ml/colombia.py` marca edificios sin ningún otro a menos de 100 m en los 32 departamentos y Bogotá:

1. **Buscar.** Une los edificios de Google Open Buildings (2023) con los que solo tiene [Microsoft](https://github.com/microsoft/GlobalMLBuildingFootprints), separa los que están solos y guarda todos. Hasta 600 por departamento forman la muestra que se ve de lejos.
2. **Entrenar.** Cuatro modelos aprenden a distinguir esos edificios de terrenos vacíos en imágenes Sentinel-2 del año, y se miden en zonas que nunca vieron.
3. **Revisar cada día.** `Revisión diaria` tiene cuatro horarios, desde las 5:23 a. m. de Bogotá, porque GitHub a veces se salta alguno. Solo trabaja el primero que corra. Lee solo las pasadas nuevas, actualiza la señal de los edificios que se ven sin nubes y guarda los datos en `developer` y después en `main`. Si `developer` tiene código sin publicar, a `main` pasan solo los datos.

El satélite pasa por cada lugar cada 2 a 5 días, así que cada mañana cambia una parte del país. La señal indica qué tan raro sería ver lo mismo en un terreno vacío:

- **alta**: solo pasa en 2 de cada 100.
- **media**: hasta en 15 de cada 100.
- **baja**: no se distingue. El edificio puede seguir ahí, tapado por árboles o demasiado pequeño.

Lo que solo tiene Microsoft se muestra con señal alta o media: en una muestra revisada a ojo, casi ninguno de señal baja era un techo. Los demás siguen en `data/colombia.csv` y aparecen si una imagen nueva los confirma.

El proceso no descubre edificios que no estén en las fuentes: en Sentinel-2 una casa ocupa uno o dos píxeles. En la Amazonia se omiten las construcciones con menos de 5 vecinas en 10 km, porque pueden ser de pueblos en aislamiento.

Los límites departamentales vienen de OpenStreetMap por geoBoundaries (ODbL) y la cobertura de árboles de ESA WorldCover 2021 (CC BY 4.0). `GET /api/buildings` entrega la muestra y los totales. `GET /api/buildings/:x/:y` entrega todos los edificios de un cuadro de medio grado, donde `x` e `y` son la longitud y la latitud divididas por 0,5 y redondeadas hacia abajo.

Para repetir el entrenamiento: Actions > Entrenar > Run workflow.

### Grupos pequeños

`python ml/colombia.py ampliar` también busca conjuntos de 2 a 20 edificios cercanos entre sí, sin ningún otro a menos de 100 m. Salen de los datos de Google y Microsoft, sin comprobarlos en el satélite, y siguen las mismas exclusiones que los edificios solos. `GET /api/groups` entrega el total y las zonas, y `GET /api/groups/:x/:y` los grupos de una zona como `[lon, lat, departamento, edificios, m²]`.

Lo que falta en las dos fuentes y alguien reconoce en una foto se anota en `ml/insumos/vistos.csv`. Los grupos anotados ahí llevan la fecha de la foto en vez del área. Para saber por qué un lugar no sale: Actions > Entrenar > `mirar`, con sus coordenadas en `lugares`.

Los límites departamentales recortan la costa. `ml/candidatos.py` completa el litoral y las islas, incluidos los cayos de San Andrés, Gorgona y Malpelo.

### Coca por municipio

`python ml/coca.py` (en Actions: Entrenar > `coca`) junta dos fuentes abiertas de datos.gov.co: las hectáreas de coca que mide el SIMCI para el Ministerio de Justicia y la infraestructura de producción destruida que reporta el Ministerio de Defensa. `GET /api/coca` las entrega por municipio.

`python ml/tendencias.py` corre después: junta la serie desde 2001 con la erradicación, la infraestructura destruida, los vecinos y la geografía de cada municipio, y prueba tres modelos con años que no han visto. Entre 2022 y 2024 ninguno le ganó a suponer que el año siguiente será igual (14 % de error contra 19 % del mejor), así que el mapa usa esa regla con el rango de sus errores reales. Los factores acompañan los cambios, no prueban causas.

`python ml/contexto.py` (en Actions: Entrenar > `contexto`) reúne por municipio la pobreza extrema, la distancia a la red vial nacional, los cultivos legales, la educación media y los homicidios. `python ml/causas.py` los compara con la coca:

- **No mejoran la proyección.** Con ellos el mejor modelo se equivoca en 19,4 % de las hectáreas y sin ellos en 18,8 %. Suponer que todo sigue igual se equivoca en 14,2 %.
- **Sí distinguen a los municipios con coca.** El modelo tiene un AUC de 0,91 en departamentos que no ha visto. Lo que más pesa es la distancia a una vía nacional, el tamaño del municipio y los homicidios.

Son asociaciones, no causas. El análisis completo, con sus límites, está en [`cuadernos/coca_por_municipio.ipynb`](cuadernos/coca_por_municipio.ipynb) y las imágenes en `docs/coca`. El cuaderno se arma con `python ml/armar_cuaderno.py`, después de instalar `ml/requirements-cuaderno.txt`.

El dato describe el municipio entero. No se cruza con los techos: tener una casa en un municipio con coca no dice nada de quien vive ahí.

## Organización

```
src/geo        UTM, celdas y cuadrícula
src/sentinel   búsqueda de escenas, lectura de imágenes y teselas
src/clouds     capas de nubes
src/aircraft   consulta de aviones y reparto por WebSocket
```

## Ramas

`main` tiene lo publicado y `developer` lo que está en curso. Cada función sale de `developer` en una rama `feature/nombre` y vuelve con un merge.
