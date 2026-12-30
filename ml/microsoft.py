"""Edificios de Microsoft, para llenar los huecos de los datos de Google."""

import gzip
import json
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
import requests

# La lista vive en una carpeta con fecha. Al actualizarla conviene revisar el repositorio
# microsoft/GlobalMLBuildingFootprints.
LISTA = "https://bfppub.blob.core.windows.net/%24web/2026-08-13/dataset-links.csv"
METROS_POR_GRADO = 111_195


def caja_de(quadkey: str) -> tuple[float, float, float, float]:
    """Oeste, sur, este y norte de una tesela de Bing."""
    x = y = 0
    for cifra in quadkey:
        x, y = 2 * x + (int(cifra) & 1), 2 * y + (int(cifra) >> 1)
    lado = 2 ** len(quadkey)
    norte, sur = (float(np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * f / lado))))) for f in (y, y + 1))
    return x / lado * 360 - 180, sur, (x + 1) / lado * 360 - 180, norte


def medir(linea: str) -> tuple[float, float, float, float] | None:
    """Longitud, latitud, área y confianza de un edificio. La confianza es -1 si no la trae."""
    rasgo = json.loads(linea)
    forma = rasgo["geometry"]
    if forma["type"] != "Polygon":
        return None
    anillo = forma["coordinates"][0][:-1]
    lon = sum(p[0] for p in anillo) / len(anillo)
    lat = sum(p[1] for p in anillo) / len(anillo)
    doble = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(
        [(p[0] - lon, p[1] - lat) for p in anillo], [(p[0] - lon, p[1] - lat) for p in anillo[1:] + anillo[:1]]
    ))
    area = abs(doble) / 2 * METROS_POR_GRADO**2 * float(np.cos(np.radians(lat)))
    return lon, lat, area, rasgo["properties"].get("confidence", -1)


def leer(url: str) -> np.ndarray:
    for intento in range(4):
        try:
            respuesta = requests.get(url, timeout=180)
            respuesta.raise_for_status()
            break
        except requests.RequestException:
            if intento == 3:
                raise
            time.sleep(5 * (intento + 1))
    filas = [medir(linea) for linea in gzip.decompress(respuesta.content).decode().splitlines() if linea]
    return np.array([f for f in filas if f], np.float64).reshape(-1, 4)


def descargar(caja: tuple[float, float, float, float]) -> pd.DataFrame:
    inicio = time.time()
    lista = pd.read_csv(LISTA, dtype=str)
    oeste, sur, este, norte = caja
    cajas = np.array([caja_de(q) for q in lista.QuadKey])
    toca = (cajas[:, 0] < este) & (cajas[:, 2] > oeste) & (cajas[:, 1] < norte) & (cajas[:, 3] > sur)
    urls = lista.Url[toca].unique()
    print(f"Microsoft: {len(urls)} archivos", flush=True)
    with ProcessPoolExecutor(4) as procesos:
        partes = list(procesos.map(leer, urls))
    tabla = pd.DataFrame(np.concatenate(partes), columns=["lon", "lat", "area", "conf"])
    tabla = tabla[tabla.lon.between(oeste, este) & tabla.lat.between(sur, norte)].reset_index(drop=True)
    print(f"Microsoft: {len(tabla)} edificios, {time.time() - inicio:.0f} s", flush=True)
    return tabla.astype({"area": np.float32, "conf": np.float32})
