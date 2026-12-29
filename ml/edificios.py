"""Busca edificios solos y revisa si se notan en las imágenes de este año.

A 10 m por píxel una casa es apenas un punto. Por eso la ubicación viene de Google Open
Buildings, que la detectó con imágenes de 50 cm, y los modelos solo dicen si en ese punto
hay una señal distinta a la de un terreno vacío.
"""

import json
import os
import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from rasterio.warp import transform
from scipy.spatial import cKDTree
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold

from datos import Escena, cargar_edificios, componer
from modelos import SEMILLA, RedEntrenada, modelos_de_tabla
from rasgos import normalizar
from zonas import zonas_permitidas

SALIDA = Path(__file__).parent.parent / "data"
CUADRO_M = 50
# Sin ningún otro edificio a dos cuadros a la redonda.
AISLAMIENTO_M = 2 * CUADRO_M
CONFIANZA_MINIMA = 0.75
AREA_MINIMA_M2 = 15
VACIO_M = 200
VACIOS_POR_EDIFICIO = 3
MARGEN_GRADOS = 0.003
PARCHE = 24
MAX_MUESTRAS_RED = 24_000
PLIEGUES = 5
# Qué parte de los terrenos vacíos llega a una señal así por casualidad.
FALSOS_ALTA, FALSOS_MEDIA = 0.02, 0.15


def a_metros(tabla: pd.DataFrame, crs: str) -> np.ndarray:
    xs, ys = transform("EPSG:4326", crs, tabla.longitude.tolist(), tabla.latitude.tolist())
    return np.column_stack([xs, ys]).reshape(-1, 2)


def buscar_aislados(edificios: pd.DataFrame, puntos: np.ndarray) -> pd.DataFrame:
    """Cuenta como vecino cualquier edificio, aunque su detección sea dudosa."""
    if len(edificios) < 2:
        return edificios.assign(vecino_m=np.inf, x=puntos[:, 0], y=puntos[:, 1])
    distancia = cKDTree(puntos).query(puntos, k=2)[0][:, 1]
    tabla = edificios.assign(vecino_m=distancia, x=puntos[:, 0], y=puntos[:, 1])
    return tabla[
        (tabla.vecino_m > AISLAMIENTO_M)
        & (tabla.confidence >= CONFIANZA_MINIMA)
        & (tabla.area_in_meters >= AREA_MINIMA_M2)
    ]


def a_pixeles(escena: Escena, puntos: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Fila y columna de cada punto, y cuáles tienen un parche completo."""
    columna = np.floor((puntos[:, 0] - escena.transform.c) / 10).astype(int)
    fila = np.floor((escena.transform.f - puntos[:, 1]) / 10).astype(int)
    alto, ancho = escena.valido.shape
    m = PARCHE // 2
    dentro = (fila >= m) & (columna >= m) & (fila < alto - m) & (columna < ancho - m)
    return np.column_stack([fila, columna]), dentro


def puntos_vacios(escena: Escena, puntos: np.ndarray, cuantos: int, azar) -> np.ndarray:
    alto, ancho = escena.valido.shape
    m = PARCHE // 2
    candidatos = np.column_stack([azar.integers(m, alto - m, cuantos * 6), azar.integers(m, ancho - m, cuantos * 6)])
    x = escena.transform.c + (candidatos[:, 1] + 0.5) * 10
    y = escena.transform.f - (candidatos[:, 0] + 0.5) * 10
    if len(puntos):
        lejos = cKDTree(puntos).query(np.column_stack([x, y]))[0] > VACIO_M
        candidatos = candidatos[lejos]
    return candidatos[:cuantos]


class ParchesPunto:
    def __init__(self, imagenes: list[np.ndarray]):
        self.imagenes = imagenes

    def tomar(self, indices: np.ndarray) -> np.ndarray:
        m = PARCHE // 2
        lote = np.empty((len(indices), self.imagenes[0].shape[0], PARCHE, PARCHE), np.float32)
        for k, (zona, fila, columna) in enumerate(indices):
            lote[k] = self.imagenes[zona][:, fila - m : fila + m, columna - m : columna + m]
        return lote


def rasgos_punto(parches: ParchesPunto, indices: np.ndarray) -> np.ndarray:
    """Compara el centro del parche con lo que lo rodea."""
    m = PARCHE // 2
    ys, xs = np.mgrid[-m:m, -m:m]
    radio = np.maximum(np.abs(ys), np.abs(xs))
    centro, borde, afuera = radio <= 1, (radio > 1) & (radio <= 4), radio > 6
    partes = []
    for i in range(0, len(indices), 4096):
        p = parches.tomar(indices[i : i + 4096])
        medio, fondo = p[:, :, centro], p[:, :, afuera]
        media_fondo, desvio = fondo.mean(-1), fondo.std(-1) + 0.05
        partes.append(
            np.concatenate(
                [
                    medio.mean(-1),
                    medio.max(-1),
                    medio.min(-1),
                    (medio.mean(-1) - media_fondo) / desvio,
                    (medio.max(-1) - media_fondo) / desvio,
                    p[:, :, borde].mean(-1) - media_fondo,
                    desvio,
                ],
                axis=1,
            )
        )
    return np.concatenate(partes)


def cruzar(donde: np.ndarray, y: np.ndarray, imagenes: list[np.ndarray]):
    """Predice cada zona con modelos que nunca la vieron y ubica la señal frente a terrenos vacíos."""
    parches = ParchesPunto(imagenes)
    x, grupo = rasgos_punto(parches, donde), donde[:, 0]
    nombres = [*modelos_de_tabla(), "Red convolucional"]
    puntaje = {n: np.zeros(len(y)) for n in nombres}
    # Parte de los terrenos vacíos de control con un puntaje igual o mayor.
    azar_vacio = np.ones(len(y))
    for vuelta, (resto, prueba) in enumerate(GroupKFold(min(PLIEGUES, len(set(grupo)))).split(x, y, grupo)):
        inicio = time.time()
        azar = np.random.default_rng(SEMILLA + vuelta)
        zonas = np.unique(grupo[resto])
        es_control = np.isin(grupo[resto], azar.choice(zonas, max(1, len(zonas) // 4), replace=False))
        control, entrena = resto[es_control], resto[~es_control]
        vacios = control[y[control] == 0]
        partes = []

        def usar(nombre, p_vacio, p_prueba):
            puntaje[nombre][prueba] = p_prueba
            orden = np.sort(p_vacio)
            rango = lambda p: np.searchsorted(orden, p, side="left") / len(orden)  # noqa: E731
            partes.append((rango(p_vacio), rango(p_prueba)))

        for nombre, modelo in modelos_de_tabla().items():
            modelo.fit(x[entrena], y[entrena])
            usar(nombre, modelo.predict_proba(x[vacios])[:, 1], modelo.predict_proba(x[prueba])[:, 1])
        muestra = azar.choice(entrena, min(len(entrena), MAX_MUESTRAS_RED), replace=False)
        red = RedEntrenada(parches, epocas=8).fit(donde[muestra], y[muestra], donde[control], y[control])
        usar("Red convolucional", red.predict(donde[vacios]), red.predict(donde[prueba]))

        junto_vacio = np.sort(np.mean([p[0] for p in partes], axis=0))
        junto = np.mean([p[1] for p in partes], axis=0)
        azar_vacio[prueba] = 1 - np.searchsorted(junto_vacio, junto, side="left") / len(junto_vacio)
        print(f"Pliegue {vuelta + 1}: {len(entrena)} muestras, {time.time() - inicio:.0f} s", flush=True)
    return puntaje, azar_vacio


def medir(y, puntaje, azar_vacio) -> dict:
    def anotar(p):
        corte = np.quantile(p[y == 0], 1 - FALSOS_ALTA)
        return {
            "auc": round(float(roc_auc_score(y, p)), 3),
            f"encuentra_con_{round(FALSOS_ALTA * 100)}_por_ciento_de_falsos": round(float((p[y == 1] > corte).mean()), 3),
        }

    medidas = {nombre: anotar(p) for nombre, p in puntaje.items()}
    medidas["Combinación"] = anotar(-azar_vacio)
    return medidas


def nivel(falsos: float) -> str:
    return "alta" if falsos <= FALSOS_ALTA else "media" if falsos <= FALSOS_MEDIA else "baja"


def main() -> None:
    zonas = zonas_permitidas(int(os.environ.get("ZONAS") or 0) or None)
    hoy = date.today()
    todos = cargar_edificios(zonas, MARGEN_GRADOS)
    escenas, tablas, dondes, ys, por_zona = [], [], [], [], {}
    for zona in zonas:
        try:
            escena = componer(zona, f"{hoy.year}-01-01", hoy.isoformat())
        except Exception as error:  # Una zona sin imágenes no debe detener las demás.
            print(f"{zona.nombre}: omitida, {error}", flush=True)
            continue
        puntos = a_metros(todos[zona.nombre], escena.crs)
        solos = buscar_aislados(todos[zona.nombre], puntos)
        pixeles, dentro = a_pixeles(escena, solos[["x", "y"]].to_numpy())
        solos, pixeles = solos[dentro], pixeles[dentro]
        indice = len(escenas)
        azar = np.random.default_rng(SEMILLA + indice)
        vacios = puntos_vacios(escena, puntos, max(200, VACIOS_POR_EDIFICIO * len(solos)), azar)
        escena.imagen = normalizar(escena.imagen)
        escenas.append(escena)
        tablas.append(solos.assign(indice=indice))
        for grupo, clase in ((pixeles, 1), (vacios, 0)):
            dondes.append(np.column_stack([np.full(len(grupo), indice), grupo]))
            ys.append(np.full(len(grupo), clase))
        por_zona[zona.nombre] = {"edificios": int(len(todos[zona.nombre])), "aislados": int(len(solos))}
        print(f"{zona.nombre}: {len(todos[zona.nombre])} edificios, {len(solos)} aislados, {len(vacios)} vacíos", flush=True)
    donde, y = np.concatenate(dondes), np.concatenate(ys)
    puntaje, azar_vacio = cruzar(donde, y, [e.imagen for e in escenas])
    medidas = medir(y, puntaje, azar_vacio)

    tabla = pd.concat(tablas)
    tabla["senal"] = [nivel(v) for v in azar_vacio[y == 1]]
    niveles = tabla.senal.value_counts().to_dict()
    for indice, escena in enumerate(escenas):
        por_zona[escena.zona.nombre]["senal_alta"] = int(((tabla.indice == indice) & (tabla.senal == "alta")).sum())
    resumen = {
        "generado": hoy.isoformat(),
        "aislamiento_m": AISLAMIENTO_M,
        "aislados": len(tabla),
        "senal": {n: int(niveles.get(n, 0)) for n in ("alta", "media", "baja")},
        "modelos": medidas,
        "por_zona": por_zona,
    }
    print(json.dumps(resumen, ensure_ascii=False, indent=2), flush=True)
    focos = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [round(f.longitude, 5), round(f.latitude, 5)]},
            "properties": {
                "zona": escenas[f.indice].zona.nombre,
                "area": round(f.area_in_meters),
                "vecino": None if np.isinf(f.vecino_m) else round(f.vecino_m),
                "senal": f.senal,
                "imagen": escenas[f.indice].fechas[-1],
            },
        }
        for f in tabla.itertuples()
    ]
    SALIDA.mkdir(exist_ok=True)
    (SALIDA / "edificios-resumen.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2) + "\n")
    coleccion = {"type": "FeatureCollection", "features": focos}
    (SALIDA / "edificios.geojson").write_text(json.dumps(coleccion, ensure_ascii=False, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
