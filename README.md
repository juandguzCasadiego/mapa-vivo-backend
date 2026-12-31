# Mapa Vivo: backend

API behind the global map. It gathers clouds, aircraft and satellite images, and works out the grid of hectares. It needs no keys and no database.

## Usage

Requires Node 22 or later.

```bash
npm install
cp .env.example .env
npm run dev
```

It runs at `http://localhost:4000`.

## Routes

| Route | Answer |
| --- | --- |
| `GET /api/health` | Service status |
| `GET /api/clouds` | Latest image from each geostationary satellite |
| `GET /api/cells?lon&lat&size` | Cell containing the point and its last pass. `size` is 100 (1 ha), 50 (2,500 m², default) or 10 (100 m²) |
| `GET /api/grid?west&south&east&north&size` | Grid lines as GeoJSON |
| `GET /api/sentinel/:z/:x/:y` | Sentinel-2 WebP tile, zoom 11 to 15 |
| `GET /api/buildings`, `/api/groups`, `/api/settlements`, `/api/coca` | Detections and official data for Colombia, described below |
| `WS /api/aircraft` | The client sends `{lon, lat, radiusNm}` and receives the aircraft in that area |

Data fields, file names and Python identifiers keep their original Spanish names, such as `hectareas` or `departamento`, because the daily process and the map depend on them.

## How live each source is

| Data | Source | Frequency | Detail |
| --- | --- | --- | --- |
| Aircraft | adsb.fi | 10 seconds | Exact position |
| Clouds over the Americas, East Asia and Oceania | NASA GIBS (GOES-East, GOES-West, Himawari) | 10 minutes, 20 to 60 late | 1 to 2 km |
| Clouds over Europe, Africa and the Middle East | EUMETSAT (Meteosat) | 10 minutes | 1 to 2 km |
| Clouds over Central Asia and the Indian Ocean | EUMETSAT (Meteosat, infrared) | 15 minutes | 3 km |
| Ground | Sentinel-2 on AWS, with the Earth Search catalog | Every 3 to 5 days depending on the place | 10 m |

No public satellite streams video of the ground. Sentinel-2 is the most recent open image at this scale, and its pixel is exactly 100 m². Tiles are interpolated and sharpened to look better, but they hold no more detail than that.

## Limits

- Clouds reach 68° of latitude. Closer to the poles the geostationary image is distorted.
- The grid goes from 80° S to 84° N, the reach of UTM.
- Scenes with more clouds than `MAX_CLOUD_COVER` are dropped. Among the rest, each tile gets the newest one that is clear right there.
- In very cloudy areas no recent pass is clean, and the least covered one is shown. Two neighboring tiles may have different dates.
- Two tiles are drawn at a time, the most recent first, so small servers are not exhausted.
- The first load of an area takes 3 to 12 seconds. After that it comes from memory.
- adsb.fi is for personal, non-commercial use and allows one request per second. With many active areas, each one updates more slowly. If it answers 429, the API waits between 30 seconds and 5 minutes before asking again and keeps the last batch.

## Publishing

`render.yaml` describes the service for [Render](https://render.com). In New > Blueprint, choose this repository and confirm. The free plan sleeps after a while without visits, so the first load can take about a minute. `CORS_ORIGINS` must include the frontend address.

## Detected settlements

`ml/` trains four models to look for settlements in rural areas: logistic regression, random forest, boosted trees and a convolutional network. It uses Sentinel-2 images of the current year and learns from the buildings in [Google Open Buildings](https://sites.research.google/open-buildings/) (CC BY 4.0). A 160 m cell counts as a settlement from 4 buildings.

- Each area is predicted with models that never saw it. `data/caserios-resumen.json` has the precision and recall of each model and each area.
- A spot needs at least 3 models to agree. Those without known buildings nearby are suspicions, and they are removed from areas with less than 60% precision.
- The reference buildings also come from a model and are from 2023, so the measure is approximate.
- The territories of isolated Indigenous peoples are excluded in `ml/zonas.py`, and the program stops if an area touches them. Do not remove them.

Results are served at `GET /api/settlements`.

### Isolated buildings in each department

`ml/colombia.py` marks buildings with no other within 100 m in the 32 departments and Bogotá:

1. **Find.** It joins the buildings from Google Open Buildings (2023) with those found only in [Microsoft](https://github.com/microsoft/GlobalMLBuildingFootprints), separates the isolated ones and keeps them all. Up to 600 per department form the sample shown from far away.
2. **Train.** Four models learn to tell those buildings from empty land in Sentinel-2 images of the year, and are measured in areas they never saw.
3. **Check every day.** `Daily check` has four schedules, from 5:23 a.m. in Bogotá, because GitHub sometimes skips one. Only the first to run does the work. It reads only the new passes, updates the signal of the buildings seen without clouds and saves the data to `developer` and then to `main`. If `developer` has unpublished code, only the data goes to `main`.

The satellite passes over each place every 2 to 5 days, so part of the country changes each morning. The signal says how unusual it would be to see the same on empty land:

- **alta** (high): it only happens in 2 of every 100.
- **media** (medium): in up to 15 of every 100.
- **baja** (low): not visible. The building may still be there, under trees or too small.

Buildings found only in Microsoft are shown with a high or medium signal: in a sample checked by eye, almost none with a low signal was a roof. The rest stay in `data/colombia.csv` and appear if a new image confirms them.

The process does not discover buildings missing from the sources: in Sentinel-2 a house takes one or two pixels. In the Amazon, buildings with fewer than 5 neighbors within 10 km are left out, because they may belong to isolated peoples.

Department boundaries come from OpenStreetMap through geoBoundaries (ODbL) and tree cover from ESA WorldCover 2021 (CC BY 4.0). `GET /api/buildings` serves the sample and the totals. `GET /api/buildings/:x/:y` serves every building of a half-degree square, where `x` and `y` are the longitude and latitude divided by 0.5 and rounded down.

To repeat the training: Actions > Train > Run workflow.

### Small groups

`python ml/colombia.py ampliar` also looks for sets of 2 to 20 buildings close to each other, with no other within 100 m. They come from Google and Microsoft data, without a satellite check, and follow the same exclusions as isolated buildings. `GET /api/groups` serves the total and the areas, and `GET /api/groups/:x/:y` the groups of an area as `[lon, lat, department, buildings, m²]`.

What both sources lack and someone recognizes in a photo is written down in `ml/insumos/vistos.csv`. Those groups carry the date of the photo instead of the area. To find out why a place does not show: Actions > Train > `mirar`, with its coordinates in `lugares`.

Department boundaries cut the coast. `ml/candidatos.py` completes the shoreline and the islands, including the cays of San Andrés, Gorgona and Malpelo.

### Coca by municipality

`python ml/coca.py` joins two open sources from datos.gov.co: the hectares of coca measured by SIMCI for the Ministry of Justice and the destroyed production infrastructure reported by the Ministry of Defense. `GET /api/coca` serves them by municipality.

`python ml/tendencias.py` (in Actions: Train > `coca`) runs both. It joins the series since 2001 with eradication, destroyed infrastructure, neighbors and the geography of each municipality, and tests three models on years they have not seen. Between 2022 and 2024 none beat assuming that the following year will be the same (14% error against 19% for the best one), so the map uses that rule with the range of its real errors.

`python ml/contexto.py` (in Actions: Train > `contexto`) gathers extreme poverty, distance to the national road network, legal crops, upper secondary enrollment and homicides by municipality. `python ml/causas.py` compares them with coca:

- **They do not improve the forecast.** With them the best model misplaces 19.4% of the hectares, and without them 18.8%. Assuming that nothing changes misplaces 14.2%.
- **They do set municipalities with coca apart.** The model reaches an AUC of 0.91 in departments it has not seen. The heaviest factors are the distance to a national road, the size of the municipality and homicides.

`causas.py` also writes `data/coca-asociaciones.json`, with six factors of each municipality next to the typical values with and without coca. The map shows them on the municipality card. Run it again after updating the coca or the context.

These are associations, not causes. The full analysis, with its limits, is in [`notebooks/coca_by_municipality.ipynb`](notebooks/coca_by_municipality.ipynb) and the images in `docs/coca`. The notebook is built with `python ml/build_notebook.py`, after installing `ml/requirements-notebook.txt`.

The data describes the whole municipality. It is not crossed with the roofs: having a house in a municipality with coca says nothing about the people who live there.

## Structure

```
src/geo        UTM, cells and grid
src/sentinel   scene search, image reading and tiles
src/clouds     cloud layers
src/aircraft   aircraft requests and WebSocket sharing
ml             data, models and analysis in Python
notebooks      analysis of coca by municipality
```

## Branches

`main` holds what is published and `developer` what is in progress. Each feature leaves `developer` on a `feature/name` branch and comes back with a merge.
