"""Lee una pasada de Sentinel-2 solo donde hay puntos de interés."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime

import numpy as np
import rasterio
from rasterio.warp import transform
from rasterio.windows import Window
from scipy.ndimage import uniform_filter

from candidatos import CAJA
from datos import BANDAS, CATALOGO, VISIBLE, pedir

PARCHE = 24
MITAD = PARCHE // 2
NUBES_MAXIMAS = 80
# Con menos parches no se sabe cuáles son los colores normales de la pasada.
PUNTOS_MINIMOS = 8


@dataclass
class Pasada:
    id: str
    cuadro: str
    fecha: str
    nubes: float
    recursos: dict[str, str]


def buscar_pasadas(desde: datetime, hasta: datetime) -> list[Pasada]:
    """Todas las pasadas sobre Colombia entre dos momentos, página por página."""
    cuerpo = {
        "collections": ["sentinel-2-l2a"],
        "bbox": list(CAJA),
        "datetime": f"{desde:%Y-%m-%dT%H:%M:%SZ}/{hasta:%Y-%m-%dT%H:%M:%SZ}",
        "query": {"eo:cloud_cover": {"lt": NUBES_MAXIMAS}},
        "limit": 200,
        "fields": {
            "include": ["id", "properties.datetime", "properties.eo:cloud_cover", "properties.grid:code"]
            + [f"assets.{a}.href" for a in [*BANDAS, "scl"]],
            "exclude": ["links", "geometry"],
        },
    }
    pasadas = []
    while True:
        pagina = pedir("POST", CATALOGO, json=cuerpo).json()
        for item in pagina["features"]:
            datos, recursos = item["properties"], item["assets"]
            if any(a not in recursos for a in [*BANDAS, "scl"]):
                continue
            pasadas.append(
                Pasada(
                    item["id"],
                    datos["grid:code"],
                    datos["datetime"][:10],
                    datos["eo:cloud_cover"],
                    {a: recursos[a]["href"] for a in [*BANDAS, "scl"]},
                )
            )
        siguiente = next((e for e in pagina.get("links", []) if e["rel"] == "next"), None)
        if not siguiente:
            return pasadas
        cuerpo = {**cuerpo, **siguiente.get("body", {})}


def leer_bloques(url: str, filas: np.ndarray, columnas: np.ndarray, lado: int) -> np.ndarray:
    """Parches cuadrados desde esa fila y columna. Baja solo los bloques que tocan."""
    with rasterio.open(url) as fuente:
        alto, ancho = fuente.shape
        bf, bc = fuente.block_shapes[0]
        tocados = {
            (f, c)
            for df in (0, lado - 1)
            for dc in (0, lado - 1)
            for f, c in zip(((filas + df) // bf).tolist(), ((columnas + dc) // bc).tolist())
        }
        # Las páginas que nadie escribe no ocupan memoria.
        lienzo = np.zeros((alto, ancho), np.uint16)
        for f, c in sorted(tocados):
            y, x = f * bf, c * bc
            h, w = min(bf, alto - y), min(bc, ancho - x)
            lienzo[y : y + h, x : x + w] = fuente.read(1, window=Window(x, y, w, h))
    return np.stack([lienzo[f : f + lado, c : c + lado] for f, c in zip(filas, columnas)])


def ubicar(pasada: Pasada, lon: np.ndarray, lat: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Índice, fila y columna de los puntos cuyo parche cabe en la pasada."""
    with rasterio.open(pasada.recursos["blue"]) as fuente:
        crs, matriz, (alto, ancho) = fuente.crs, fuente.transform, fuente.shape
    xs, ys = (np.array(v) for v in transform("EPSG:4326", crs, lon.tolist(), lat.tolist()))
    columna = np.floor((xs - matriz.c) / 10).astype(int)
    fila = np.floor((matriz.f - ys) / 10).astype(int)
    dentro = (fila >= MITAD) & (columna >= MITAD) & (fila < alto - MITAD - 2) & (columna < ancho - MITAD - 2)
    return np.flatnonzero(dentro), fila[dentro] - MITAD, columna[dentro] - MITAD


def leer_parches(pasada: Pasada, lon: np.ndarray, lat: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Índices de los puntos que se ven sin nubes, y sus parches de reflectancia."""
    nada = np.empty(0, int), np.empty((0, len(BANDAS), PARCHE, PARCHE), np.float32)
    indice, fila, columna = ubicar(pasada, lon, lat)
    if len(indice) == 0:
        return nada
    clase = leer_bloques(pasada.recursos["scl"], fila // 2, columna // 2, MITAD)
    limpio = np.isin(clase, VISIBLE)
    # El centro debe verse del todo, y casi todo lo que lo rodea.
    claro = limpio[:, 4:8, 4:8].all((1, 2)) & (limpio.mean((1, 2)) > 0.9)
    indice, fila, columna = indice[claro], fila[claro], columna[claro]
    if len(indice) < PUNTOS_MINIMOS:
        return nada

    def banda(nombre: str) -> np.ndarray:
        if not nombre.startswith("swir"):
            return leer_bloques(pasada.recursos[nombre], fila, columna, PARCHE)
        # Estas bandas son de 20 m: cada píxel se repite para igualar a las demás.
        grueso = leer_bloques(pasada.recursos[nombre], fila // 2, columna // 2, MITAD + 1)
        doble = grueso.repeat(2, axis=1).repeat(2, axis=2)
        return np.stack([p[f % 2 : f % 2 + PARCHE, c % 2 : c % 2 + PARCHE] for p, f, c in zip(doble, fila, columna)])

    with ThreadPoolExecutor(3) as hilos:
        capas = np.stack(list(hilos.map(banda, BANDAS)), axis=1).astype(np.float32) / 10_000
    lleno = capas.min((1, 2, 3)) > 0
    return indice[lleno], capas[lleno]


def cociente(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return (a - b) / np.maximum(a + b, 1e-3)


def normalizar_parches(parches: np.ndarray, referencia: np.ndarray) -> np.ndarray:
    """Mide cada capa respecto a lo habitual en los parches de referencia de la misma pasada."""

    def capas(p: np.ndarray) -> np.ndarray:
        azul, verde, rojo, nir, swir1, swir2 = p.transpose(1, 0, 2, 3)
        brillo = (azul + verde + rojo) / 3
        lado = (1, 3, 3)
        textura = np.sqrt(np.maximum(uniform_filter(brillo**2, lado) - uniform_filter(brillo, lado) ** 2, 0))
        extra = [
            cociente(nir, rojo),
            cociente(swir1, nir),
            cociente(verde, swir1),
            cociente(swir1 + rojo, nir + azul),
            brillo,
            textura,
        ]
        return np.stack([azul, verde, rojo, nir, swir1, swir2, *extra], axis=1)

    muestra = capas(referencia)[:, :, ::3, ::3].transpose(1, 0, 2, 3).reshape(12, -1)
    bajo, medio, alto = np.percentile(muestra, [16, 50, 84], axis=1)
    escala = np.maximum((alto - bajo) / 2, 1e-4)
    normal = (capas(parches) - medio[:, None, None]) / escala[:, None, None]
    return np.clip(normal, -20, 20).astype(np.float32)


def rasgos_parche(p: np.ndarray) -> np.ndarray:
    """Compara el centro del parche con lo que lo rodea."""
    ys, xs = np.mgrid[-MITAD:MITAD, -MITAD:MITAD]
    radio = np.maximum(np.abs(ys), np.abs(xs))
    medio, borde, fondo = p[:, :, radio <= 1], p[:, :, (radio > 1) & (radio <= 4)], p[:, :, radio > 6]
    media_fondo, desvio = fondo.mean(-1), fondo.std(-1) + 0.05
    centro, maximo = medio.mean(-1), medio.max(-1)
    return np.concatenate(
        [
            centro,
            maximo,
            medio.min(-1),
            (centro - media_fondo) / desvio,
            (maximo - media_fondo) / desvio,
            borde.mean(-1) - media_fondo,
            desvio,
        ],
        axis=1,
    )
