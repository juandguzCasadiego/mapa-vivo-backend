"""Descarga las imágenes de Sentinel-2 de este año y los edificios de Google Open Buildings."""

import gzip
import io
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd
import rasterio
import requests
import s2sphere
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform

from zonas import Zona

CATALOGO = "https://earth-search.aws.element84.com/v1/search"
EDIFICIOS = "https://storage.googleapis.com/open-buildings-data/v3/points_s2_level_4_gzip/{}_buildings.csv.gz"
BANDAS = ["blue", "green", "red", "nir", "swir16", "swir22"]
PIXEL_M = 10
CELDA_PX = 16
MAX_ESCENAS = 8
VISTAS_SUFICIENTES = 3
# Clases de SCL que muestran el suelo: vegetación, suelo desnudo, agua y sin clasificar.
VISIBLE = [4, 5, 6, 7]


@dataclass
class Escena:
    zona: Zona
    imagen: np.ndarray  # bandas, filas, columnas
    valido: np.ndarray
    crs: str
    transform: rasterio.Affine
    fechas: list[str]


def rejilla(zona: Zona):
    huso = int((zona.lon + 180) // 6) + 1
    crs = f"EPSG:{(32600 if zona.lat >= 0 else 32700) + huso}"
    oeste, sur, este, norte = zona.caja
    xs, ys = transform("EPSG:4326", crs, [oeste, este, oeste, este], [sur, sur, norte, norte])
    paso = PIXEL_M * CELDA_PX
    x0 = np.ceil(min(xs) / paso) * paso
    y0 = np.floor(max(ys) / paso) * paso
    ancho = int((max(xs) - x0) // paso) * CELDA_PX
    alto = int((y0 - min(ys)) // paso) * CELDA_PX
    return crs, from_origin(x0, y0, PIXEL_M, PIXEL_M), alto, ancho


def pedir(metodo: str, url: str, intentos: int = 4, **opciones) -> requests.Response:
    for intento in range(intentos):
        try:
            respuesta = requests.request(metodo, url, timeout=60, **opciones)
            respuesta.raise_for_status()
            return respuesta
        except requests.RequestException:
            if intento == intentos - 1:
                raise
            time.sleep(3 * 2**intento)
    raise AssertionError


def buscar_escenas(zona: Zona, desde: str, hasta: str) -> list[dict]:
    cuerpo = {
        "collections": ["sentinel-2-l2a"],
        "bbox": list(zona.caja),
        "datetime": f"{desde}T00:00:00Z/{hasta}T23:59:59Z",
        "query": {"eo:cloud_cover": {"lt": 60}},
        "sortby": [{"field": "properties.eo:cloud_cover", "direction": "asc"}],
        "limit": 24,
    }
    return pedir("POST", CATALOGO, json=cuerpo).json()["features"]


def leer(url: str, crs, matriz, alto, ancho, resampling) -> np.ndarray:
    with rasterio.open(url) as fuente:
        with WarpedVRT(fuente, crs=crs, transform=matriz, height=alto, width=ancho, resampling=resampling) as vista:
            return vista.read(1)


def componer(zona: Zona, desde: str, hasta: str) -> Escena:
    """Mediana de las pasadas más despejadas, sin nubes ni sombras."""
    crs, matriz, alto, ancho = rejilla(zona)
    pilas, mascaras, fechas = [], [], []
    vistas = np.zeros((alto, ancho), np.uint8)
    for item in buscar_escenas(zona, desde, hasta):
        if len(pilas) == MAX_ESCENAS or (vistas >= VISTAS_SUFICIENTES).mean() > 0.97:
            break
        recursos = item["assets"]
        try:
            clase = leer(recursos["scl"]["href"], crs, matriz, alto, ancho, Resampling.nearest)
            limpio = np.isin(clase, VISIBLE)
            # No vale la pena bajar seis bandas de una pasada que casi no aporta.
            if (limpio & (vistas < VISTAS_SUFICIENTES)).mean() < 0.03:
                continue
            bandas = np.stack(
                [leer(recursos[b]["href"], crs, matriz, alto, ancho, Resampling.bilinear) for b in BANDAS]
            )
        except (rasterio.errors.RasterioError, KeyError) as error:
            print(f"  escena omitida {item['id']}: {error}", flush=True)
            continue
        limpio &= bandas.min(axis=0) > 0
        pilas.append(bandas.astype(np.uint16))
        mascaras.append(limpio)
        vistas += limpio
        fechas.append(item["properties"]["datetime"][:10])
    if not pilas:
        raise RuntimeError(f"Sin imágenes útiles en {zona.nombre}")
    mascara = np.stack(mascaras)
    imagen = np.zeros((len(BANDAS), alto, ancho), np.float32)
    for b in range(len(BANDAS)):
        for fila in range(0, alto, 256):
            corte = slice(fila, fila + 256)
            datos = np.stack([p[b, corte] for p in pilas]).astype(np.float32)
            datos[~mascara[:, corte]] = np.nan
            with np.errstate(all="ignore"):
                imagen[b, corte] = np.nan_to_num(np.nanmedian(datos, axis=0))
    return Escena(zona, imagen / 10_000, vistas > 0, crs, matriz, sorted(fechas))


def celdas_s2(zona: Zona) -> set[str]:
    oeste, sur, este, norte = zona.caja
    esquinas = [(oeste, sur), (oeste, norte), (este, sur), (este, norte)]
    return {
        s2sphere.CellId.from_lat_lng(s2sphere.LatLng.from_degrees(lat, lon)).parent(4).to_token() for lon, lat in esquinas
    }


def cargar_edificios(zonas: list[Zona], margen: float = 0.0) -> dict[str, pd.DataFrame]:
    """Recorre cada archivo una vez y guarda solo los edificios de las zonas.

    El margen, en grados, incluye vecinos que quedan justo afuera.
    """
    partes: dict[str, list[pd.DataFrame]] = {z.nombre: [] for z in zonas}
    por_celda: dict[str, list[Zona]] = {}
    for zona in zonas:
        for celda in celdas_s2(zona):
            por_celda.setdefault(celda, []).append(zona)
    for celda, dentro in sorted(por_celda.items()):
        inicio = time.time()
        with requests.get(EDIFICIOS.format(celda), stream=True, timeout=120) as respuesta:
            if respuesta.status_code == 404:
                print(f"  {celda}: sin archivo de edificios", flush=True)
                continue
            respuesta.raise_for_status()
            texto = io.BufferedReader(gzip.GzipFile(fileobj=respuesta.raw), 1 << 20)
            columnas = ["latitude", "longitude", "area_in_meters", "confidence"]
            for trozo in pd.read_csv(texto, usecols=columnas, chunksize=1_000_000):
                for zona in dentro:
                    o, s, e, n = zona.caja
                    elegido = trozo[
                        trozo.longitude.between(o - margen, e + margen) & trozo.latitude.between(s - margen, n + margen)
                    ]
                    if len(elegido):
                        partes[zona.nombre].append(elegido)
        print(f"  {celda}: {time.time() - inicio:.0f} s", flush=True)
    vacio = pd.DataFrame(columns=["latitude", "longitude", "area_in_meters", "confidence"], dtype=float)
    return {nombre: pd.concat(p) if p else vacio for nombre, p in partes.items()}


def contar_edificios(escena: Escena, edificios: pd.DataFrame) -> np.ndarray:
    alto, ancho = escena.valido.shape
    conteo = np.zeros((alto // CELDA_PX, ancho // CELDA_PX), np.int32)
    if len(edificios) == 0:
        return conteo
    xs, ys = transform("EPSG:4326", escena.crs, edificios.longitude.tolist(), edificios.latitude.tolist())
    paso = PIXEL_M * CELDA_PX
    columnas = np.floor((np.array(xs) - escena.transform.c) / paso).astype(int)
    filas = np.floor((escena.transform.f - np.array(ys)) / paso).astype(int)
    dentro = (filas >= 0) & (columnas >= 0) & (filas < conteo.shape[0]) & (columnas < conteo.shape[1])
    np.add.at(conteo, (filas[dentro], columnas[dentro]), 1)
    return conteo
