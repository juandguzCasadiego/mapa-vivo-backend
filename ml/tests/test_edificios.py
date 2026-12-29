import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))

import edificios  # noqa: E402
import zonas  # noqa: E402
from datos import Escena, rejilla  # noqa: E402
from rasgos import normalizar  # noqa: E402


def tabla(confianza, area=40.0):
    n = len(confianza)
    return pd.DataFrame({"longitude": np.zeros(n), "latitude": np.zeros(n), "area_in_meters": area, "confidence": confianza})


def test_solo_cuenta_si_no_hay_nada_a_dos_cuadros():
    puntos = np.array([[0, 0], [90, 0], [500, 0], [500, 101], [2000, 0]], float)
    solos = edificios.buscar_aislados(tabla([0.9] * 5), puntos)
    assert solos.x.tolist() == [500, 500, 2000]


def test_un_vecino_dudoso_tambien_rompe_el_aislamiento():
    puntos = np.array([[0, 0], [60, 0], [900, 0]], float)
    solos = edificios.buscar_aislados(tabla([0.9, 0.66, 0.7]), puntos)
    assert len(solos) == 0


def test_los_modelos_notan_una_casa_en_zonas_nuevas(monkeypatch):
    monkeypatch.setattr(edificios, "PLIEGUES", 3)
    imagenes, donde, y = [], [], []
    base = np.array([0.03, 0.05, 0.03, 0.35, 0.15, 0.07])[:, None, None]
    for z in range(6):
        azar = np.random.default_rng(z)
        imagen = (base + azar.normal(0, 0.006, (6, 600, 600))).astype(np.float32)
        casas = azar.integers(20, 580, (120, 2))
        for f, c in casas:
            imagen[:, f : f + 2, c] += np.array([0.1, 0.1, 0.12, -0.08, 0.1, 0.12])[:, None]
        crs, matriz, _, _ = rejilla(zonas.ZONAS[z])
        escena = Escena(zonas.ZONAS[z], imagen, np.ones((600, 600), bool), crs, matriz, ["2026-06-01"])
        puntos = np.column_stack([matriz.c + casas[:, 1] * 10, matriz.f - casas[:, 0] * 10])
        vacios = edificios.puntos_vacios(escena, puntos, 200, azar)
        imagenes.append(normalizar(imagen))
        for grupo, clase in ((casas, 1), (vacios, 0)):
            donde.append(np.column_stack([np.full(len(grupo), z), grupo]))
            y.append(np.full(len(grupo), clase))
    donde, y = np.concatenate(donde), np.concatenate(y)
    puntaje, falsos = edificios.cruzar(donde, y, imagenes)
    medidas = edificios.medir(y, puntaje, falsos)
    assert medidas["Combinación"]["auc"] > 0.9, medidas
    assert edificios.nivel(0.01) == "alta" and edificios.nivel(0.5) == "baja"
