"""Recorre todos los edificios conocidos de Colombia y elige los que están solos en cada departamento."""

import gzip
import io
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
import requests
import s2sphere
from rasterio.features import rasterize
from rasterio.transform import from_origin
from scipy.ndimage import distance_transform_edt, uniform_filter
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

import microsoft
from datos import EDIFICIOS
from zonas import PROTEGIDAS

LIMITES = Path(__file__).parent / "insumos" / "departamentos.geojson"
# Lugares que no están en ninguna fuente y que alguien reconoció en una foto.
VISTOS = Path(__file__).parent / "insumos" / "vistos.csv"
CAJA = (-82.0, -4.3, -66.8, 16.0)
# Los límites vienen simplificados y recortan la costa. En estas cajas de mar, sin tierra de
# otros países, cada punto que quede fuera pasa al departamento más cercano.
COSTAS = [
    (-77.3, 8.6, -73.1, 11.9),
    (-73.1, 11.4, -72.0, 12.7),
    (-72.0, 11.95, -71.0, 12.7),
    (-79.3, 1.55, -76.5, 7.1),
]
# Islas que los límites no traen, o que están más cerca de otro departamento.
ISLAS = [
    ("San Andrés y Providencia", (-82.0, 12.0, -81.2, 14.7)),
    ("San Andrés y Providencia", (-80.6, 13.4, -79.9, 14.6)),
    ("San Andrés y Providencia", (-80.1, 15.6, -78.4, 16.0)),
    ("Valle del Cauca", (-81.7, 3.9, -81.5, 4.1)),
    ("Cauca", (-78.3, 2.85, -78.05, 3.1)),
]
PASO_LIMITES = 0.005
RADIO_TIERRA_M = 6_371_000
AISLAMIENTO_M = 100
CONFIANZA_MINIMA = 0.75
AREA_MINIMA_M2 = 15
GRUPO_MAXIMO = 20
# Dos fuentes ponen el centro de un mismo techo a pocos metros. Microsoft a veces lo parte en pedazos.
MISMO_TECHO_M, PEDAZOS_M = 25, 8
# Los más grandes que solo tiene Microsoft son potreros y lagunas.
AREA_MAXIMA_M2 = 5000
PUNTOS_POR_LOTE = 1_000_000
POR_DEPARTAMENTO = 600
CELDA_REPARTO = 0.1
VACIO_M = 200
# Una construcción sin nada en muchos kilómetros de selva puede ser de un pueblo en aislamiento.
AMAZONIA = {"Amazonas", "Caquetá", "Guainía", "Guaviare", "Putumayo", "Vaupés"}
VECINOS_AMAZONIA, RADIO_AMAZONIA_M = 5, 10_000
COBERTURA = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{}_Map.tif"
ARBOLES = 10
SELVA = 0.7


def a_esfera(lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """Puntos en 3D, para medir en metros sin importar la latitud."""
    a, b = np.radians(lon), np.radians(lat)
    return RADIO_TIERRA_M * np.column_stack([np.cos(b) * np.cos(a), np.cos(b) * np.sin(a), np.sin(b)])


class Departamentos:
    def __init__(self) -> None:
        rasgos = json.loads(LIMITES.read_text())["features"]
        self.nombres = [r["properties"]["nombre"] for r in rasgos]
        oeste, sur, este, norte = CAJA
        self.forma = (round((norte - sur) / PASO_LIMITES), round((este - oeste) / PASO_LIMITES))
        matriz = from_origin(oeste, norte, PASO_LIMITES, PASO_LIMITES)
        self.mapa = rasterize(
            [(r["geometry"], i + 1) for i, r in enumerate(rasgos)], self.forma, transform=matriz, dtype=np.uint8
        )
        # Primero las islas, para que la costa no se las quede.
        for nombre, caja in ISLAS:
            trozo = self.mapa[self.ventana(caja)]
            trozo[trozo == 0] = self.nombres.index(nombre) + 1
        fila, columna = distance_transform_edt(self.mapa == 0, return_distances=False, return_indices=True)
        cercano = self.mapa[fila, columna]
        for caja in COSTAS:
            ventana = self.ventana(caja)
            trozo = self.mapa[ventana]
            trozo[trozo == 0] = cercano[ventana][trozo == 0]

    def ventana(self, caja: tuple[float, float, float, float]) -> tuple[slice, slice]:
        oeste, sur, este, norte = caja
        f0, f1 = round((CAJA[3] - norte) / PASO_LIMITES), round((CAJA[3] - sur) / PASO_LIMITES)
        c0, c1 = round((oeste - CAJA[0]) / PASO_LIMITES), round((este - CAJA[0]) / PASO_LIMITES)
        return slice(f0, f1), slice(c0, c1)

    def de(self, lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
        """Número de departamento desde 1, o 0 fuera de Colombia."""
        fila = np.floor((CAJA[3] - lat) / PASO_LIMITES).astype(int)
        columna = np.floor((lon - CAJA[0]) / PASO_LIMITES).astype(int)
        dentro = (fila >= 0) & (columna >= 0) & (fila < self.forma[0]) & (columna < self.forma[1])
        salida = np.zeros(len(fila), np.uint8)
        salida[dentro] = self.mapa[fila[dentro], columna[dentro]]
        return salida


def protegido(lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    fuera = np.zeros(len(lon), bool)
    for oeste, sur, este, norte in PROTEGIDAS.values():
        fuera |= (lon >= oeste) & (lon <= este) & (lat >= sur) & (lat <= norte)
    return fuera


def descargar_edificios() -> pd.DataFrame:
    rectangulo = s2sphere.LatLngRect(
        s2sphere.LatLng.from_degrees(CAJA[1], CAJA[0]), s2sphere.LatLng.from_degrees(CAJA[3], CAJA[2])
    )
    cubre = s2sphere.RegionCoverer()
    cubre.min_level = cubre.max_level = 4
    cubre.max_cells = 200
    partes = []
    for celda in sorted(c.to_token() for c in cubre.get_covering(rectangulo)):
        inicio, total = time.time(), 0
        with requests.get(EDIFICIOS.format(celda), stream=True, timeout=180) as respuesta:
            if respuesta.status_code == 404:
                continue
            respuesta.raise_for_status()
            texto = io.BufferedReader(gzip.GzipFile(fileobj=respuesta.raw), 1 << 20)
            columnas = ["latitude", "longitude", "area_in_meters", "confidence"]
            for trozo in pd.read_csv(texto, usecols=columnas, chunksize=2_000_000):
                cerca = trozo[trozo.longitude.between(CAJA[0], CAJA[2]) & trozo.latitude.between(CAJA[1], CAJA[3])]
                total += len(cerca)
                partes.append(cerca.astype({"area_in_meters": np.float32, "confidence": np.float32}))
        print(f"  {celda}: {total} edificios, {time.time() - inicio:.0f} s", flush=True)
    tabla = pd.concat(partes, ignore_index=True)
    return tabla.rename(columns={"latitude": "lat", "longitude": "lon", "area_in_meters": "area", "confidence": "conf"})


def sin_repetir(google: pd.DataFrame, otra: pd.DataFrame) -> pd.DataFrame:
    """Deja de la otra fuente solo lo que Google no tiene."""
    arbol = cKDTree(a_esfera(google.lon.to_numpy(), google.lat.to_numpy()))
    metros = arbol.query(a_esfera(otra.lon.to_numpy(), otra.lat.to_numpy()), distance_upper_bound=MISMO_TECHO_M, workers=-1)[0]
    nuevos = otra[~np.isfinite(metros) & (otra.area <= AREA_MAXIMA_M2)].sort_values("area", ascending=False).reset_index(drop=True)
    pares = cKDTree(a_esfera(nuevos.lon.to_numpy(), nuevos.lat.to_numpy())).query_pairs(PEDAZOS_M, output_type="ndarray")
    # Van del más grande al más pequeño, así que de cada par sobra el segundo.
    return nuevos.drop(index=np.unique(pares[:, 1])).reset_index(drop=True)


def reunir_edificios() -> pd.DataFrame:
    """Une los edificios de Google, los de Microsoft y los vistos en fotos."""
    google = descargar_edificios()
    # Microsoft casi nunca da la confianza. Su precisión medida en Suramérica es de 95 %.
    otra = microsoft.descargar(CAJA)
    otra["conf"] = otra.conf.where(otra.conf >= 0, 0.8)
    vistos = pd.read_csv(VISTOS)
    solos = vistos[vistos.edificios == 1].assign(conf=1.0)[["lon", "lat", "area", "conf"]]
    google["fuente"], solos["fuente"], otra["fuente"] = "google", "foto", "microsoft"
    conocidos = pd.concat([google, solos.astype({"area": np.float32, "conf": np.float32})], ignore_index=True)
    nuevos = sin_repetir(conocidos, otra)
    print(f"{len(google)} edificios de Google y {len(nuevos)} que solo tiene Microsoft", flush=True)
    return pd.concat([conocidos, nuevos], ignore_index=True)


def aislados(todos: pd.DataFrame, arbol: cKDTree, puntos: np.ndarray, deptos: Departamentos) -> pd.DataFrame:
    vecino = arbol.query(puntos, k=2, workers=-1)[0][:, 1]
    numero = deptos.de(todos.lon.to_numpy(), todos.lat.to_numpy())
    elegido = (
        (vecino > AISLAMIENTO_M)
        & (numero > 0)
        & (todos.conf.to_numpy() >= CONFIANZA_MINIMA)
        & (todos.area.to_numpy() >= AREA_MINIMA_M2)
        & ~protegido(todos.lon.to_numpy(), todos.lat.to_numpy())
    )
    solos = todos[elegido].assign(
        vecino=vecino[elegido], departamento=[deptos.nombres[n - 1] for n in numero[elegido]]
    )
    remoto = arbol.query(puntos[elegido], k=VECINOS_AMAZONIA + 1, workers=-1)[0][:, -1] > RADIO_AMAZONIA_M
    return solos[~(remoto & solos.departamento.isin(AMAZONIA).to_numpy())].reset_index(drop=True)


def grupos(todos: pd.DataFrame, arbol: cKDTree, puntos: np.ndarray, deptos: Departamentos) -> pd.DataFrame:
    """Conjuntos de 2 a 20 edificios cercanos entre sí, sin ningún otro a menos de 100 m."""
    lon, lat = todos.lon.to_numpy(), todos.lat.to_numpy()
    numero = deptos.de(lon, lat)
    pocos, desde, hasta = np.zeros(len(todos), bool), [], []
    dentro = np.flatnonzero((numero > 0) & ~protegido(lon, lat))
    for inicio in range(0, len(dentro), PUNTOS_POR_LOTE):
        lote = dentro[inicio : inicio + PUNTOS_POR_LOTE]
        # El propio edificio, sus vecinos posibles y uno más, que delata un grupo grande.
        metros, vecinos = arbol.query(puntos[lote], k=GRUPO_MAXIMO + 1, workers=-1)
        sirve = metros[:, -1] > AISLAMIENTO_M
        pocos[lote[sirve]] = True
        fila, columna = np.nonzero(metros[sirve] <= AISLAMIENTO_M)
        desde.append(lote[sirve][fila])
        hasta.append(vecinos[sirve][fila, columna])
    a, b = np.concatenate(desde), np.concatenate(hasta)
    posicion = np.full(len(todos), -1)
    miembros = np.flatnonzero(pocos)
    posicion[miembros] = np.arange(len(miembros))
    completa = pocos[b]
    union = coo_matrix(
        (np.ones(completa.sum(), bool), (posicion[a[completa]], posicion[b[completa]])), (len(miembros),) * 2
    )
    cuantos, etiqueta = connected_components(union, directed=False)
    # Si un miembro toca un edificio con muchos vecinos, es la orilla de algo más grande.
    roto = np.zeros(cuantos, bool)
    roto[etiqueta[posicion[a[~completa]]]] = True
    tabla = pd.DataFrame(
        {
            "grupo": etiqueta,
            "lon": lon[miembros],
            "lat": lat[miembros],
            "area": todos.area.to_numpy()[miembros],
            "seguro": (todos.conf.to_numpy() >= CONFIANZA_MINIMA)[miembros],
            "numero": numero[miembros],
        }
    )
    juntos = tabla.groupby("grupo").agg(
        lon=("lon", "mean"), lat=("lat", "mean"), edificios=("lon", "size"), area=("area", "sum"),
        seguros=("seguro", "sum"), numero=("numero", "first"),
    )
    juntos = juntos[~roto & juntos.edificios.between(2, GRUPO_MAXIMO) & (juntos.seguros > 0)]
    juntos["departamento"] = [deptos.nombres[n - 1] for n in juntos.numero]
    centro = a_esfera(juntos.lon.to_numpy(), juntos.lat.to_numpy())
    # La misma regla de los edificios solos, sin contar los del propio grupo.
    metros = arbol.query(centro, k=GRUPO_MAXIMO + VECINOS_AMAZONIA, workers=-1)[0]
    otros = metros[np.arange(len(juntos)), juntos.edificios.to_numpy() + VECINOS_AMAZONIA - 1]
    remoto = (otros > RADIO_AMAZONIA_M) & juntos.departamento.isin(AMAZONIA).to_numpy()
    fuera = remoto | protegido(juntos.lon.to_numpy(), juntos.lat.to_numpy())
    return juntos.loc[~fuera, ["lon", "lat", "departamento", "edificios", "area"]].reset_index(drop=True)


def parte_de_selva(lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """Qué parte del terreno a unos 150 m está cubierta de árboles, según ESA WorldCover."""
    salida = np.full(len(lon), np.nan, np.float32)
    lon0, lat0 = np.floor(lon / 3).astype(int) * 3, np.floor(lat / 3).astype(int) * 3
    for x0, y0 in sorted(set(zip(lon0.tolist(), lat0.tolist()))):
        aqui = (lon0 == x0) & (lat0 == y0)
        nombre = f"{'N' if y0 >= 0 else 'S'}{abs(y0):02d}{'E' if x0 >= 0 else 'W'}{abs(x0):03d}"
        try:
            with rasterio.open(COBERTURA.format(nombre)) as fuente:
                clase = fuente.read(1, out_shape=(9000, 9000))
        except rasterio.errors.RasterioError as error:
            print(f"  cobertura {nombre}: {error}", flush=True)
            continue
        arboles = uniform_filter((clase == ARBOLES).astype(np.float32), 7)
        fila = np.clip(((y0 + 3 - lat[aqui]) * 3000).astype(int), 0, 8999)
        columna = np.clip(((lon[aqui] - x0) * 3000).astype(int), 0, 8999)
        salida[aqui] = arboles[fila, columna]
    return salida


def repartir(solos: pd.DataFrame, cuantos: int = POR_DEPARTAMENTO) -> pd.DataFrame:
    """Elige edificios de todo el departamento, primero los que están en selva."""
    tabla = solos.assign(
        celda=np.floor(solos.lon / CELDA_REPARTO).astype(int) * 10_000 + np.floor(solos.lat / CELDA_REPARTO).astype(int)
    )
    tabla = tabla.sort_values(["selva", "conf"], ascending=False)
    tabla["turno"] = tabla.groupby(["departamento", "celda"]).cumcount()
    tabla = tabla.sort_values(["departamento", "turno", "selva"], ascending=[True, True, False])
    elegidos = tabla.groupby("departamento").head(cuantos)
    return elegidos.drop(columns=["celda", "turno"]).sort_values(["departamento", "lon", "lat"]).reset_index(drop=True)


def terrenos_vacios(cerca_de: pd.DataFrame, arbol: cKDTree, azar) -> pd.DataFrame:
    """Puntos sin edificios, en los mismos paisajes que los elegidos."""
    giro, lejos = azar.uniform(0, 2 * np.pi, len(cerca_de) * 4), azar.uniform(300, 4000, len(cerca_de) * 4)
    base = pd.concat([cerca_de] * 4, ignore_index=True)
    lat = base.lat + np.degrees(lejos * np.sin(giro) / RADIO_TIERRA_M)
    lon = base.lon + np.degrees(lejos * np.cos(giro) / RADIO_TIERRA_M / np.cos(np.radians(base.lat)))
    vacio = arbol.query(a_esfera(lon.to_numpy(), lat.to_numpy()), workers=-1)[0] > VACIO_M
    return pd.DataFrame({"lon": lon[vacio], "lat": lat[vacio]}).reset_index(drop=True)
