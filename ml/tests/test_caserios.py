import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import entrenar  # noqa: E402
import zonas  # noqa: E402
from datos import CELDA_PX, Escena, contar_edificios, rejilla  # noqa: E402
from rasgos import normalizar, rasgos  # noqa: E402


def escena_falsa(semilla: int, lado: int = 30) -> tuple[Escena, np.ndarray]:
    """Selva con manchas claras de techos en algunas celdas."""
    azar = np.random.default_rng(semilla)
    base = np.array([0.03, 0.05, 0.03, 0.35, 0.15, 0.07])[:, None, None]
    imagen = (base + azar.normal(0, 0.006, (6, lado * CELDA_PX, lado * CELDA_PX))).astype(np.float32)
    conteo = np.zeros((lado, lado), int)
    for _ in range(25):
        f, c = azar.integers(1, lado - 1, 2)
        conteo[f, c] = 6
        for _ in range(8):
            y, x = f * CELDA_PX + azar.integers(1, 13), c * CELDA_PX + azar.integers(1, 13)
            imagen[:, y : y + 2, x : x + 2] = np.array([0.18, 0.2, 0.24, 0.28, 0.32, 0.28])[:, None, None]
    zona = zonas.ZONAS[semilla % len(zonas.ZONAS)]
    crs, matriz, _, _ = rejilla(zona)
    return Escena(zona, imagen, np.ones(imagen.shape[1:], bool), crs, matriz, ["2026-06-01"]), conteo


def test_ninguna_zona_toca_un_territorio_protegido():
    assert len(zonas.zonas_permitidas()) == len(zonas.ZONAS)


def test_rechaza_una_zona_protegida(monkeypatch):
    monkeypatch.setattr(zonas, "ZONAS", [zonas.Zona("Prueba", -70.0, -2.0)])
    with pytest.raises(ValueError, match="protegido"):
        zonas.zonas_permitidas()


def test_ubica_los_edificios_en_su_celda():
    import pandas as pd

    escena, _ = escena_falsa(0)
    lon, lat = escena.zona.lon, escena.zona.lat
    puntos = pd.DataFrame({"longitude": [lon, lon, 0.0], "latitude": [lat, lat, 0.0]})
    crs, matriz, alto, ancho = rejilla(escena.zona)
    escena.valido = np.ones((alto, ancho), bool)
    conteo = contar_edificios(escena, puntos)
    assert conteo.sum() == 2
    f, c = np.argwhere(conteo == 2)[0]
    assert abs(f - conteo.shape[0] / 2) < 3 and abs(c - conteo.shape[1] / 2) < 3


def test_los_modelos_encuentran_caserios_en_zonas_nuevas(monkeypatch):
    monkeypatch.setattr(entrenar, "PLIEGUES", 3)
    pares = [escena_falsa(s) for s in range(6)]
    capas = [normalizar(e.imagen) for e, _ in pares]
    x = np.concatenate([rasgos(c).reshape(900, -1) for c in capas])
    donde = np.concatenate([np.argwhere(np.ones((30, 30))) for _ in pares])
    grupo = np.repeat(np.arange(6), 900)
    donde = np.column_stack([grupo, donde])
    conteo = np.concatenate([c.ravel() for _, c in pares])
    resultado = entrenar.cruzar(x, donde, conteo, grupo, capas)
    medidas = entrenar.medir(*resultado)
    assert len(medidas) == 5
    assert all(m["f1"] > 0.7 for m in medidas.values()), medidas


def test_la_bruma_no_cambia_lo_que_ven_los_modelos():
    escena, _ = escena_falsa(2)
    claras = normalizar(escena.imagen)[:6]
    con_bruma = normalizar(escena.imagen * 0.8 + 0.05)[:6]
    assert np.abs(claras - con_bruma).max() < 0.05


def test_agrupa_celdas_vecinas_y_marca_las_nuevas():
    escena, _ = escena_falsa(1)
    votos = np.zeros((30, 30), int)
    votos[5:7, 5:7] = 4
    votos[20, 20] = 3
    conteo = np.zeros((30, 30), int)
    conteo[5, 5] = 9
    focos = entrenar.agrupar(escena, votos >= 3, votos, np.full((30, 30), 0.9), conteo)
    assert [f["properties"]["nuevo"] for f in focos] == [False, True]
    assert focos[0]["properties"]["edificios"] == 9
    assert focos[0]["properties"]["hectareas"] == 10.2


def test_quita_las_sospechas_de_zonas_poco_fiables():
    foco = lambda zona, nuevo: {"properties": {"zona": zona, "nuevo": nuevo}}  # noqa: E731
    focos = [foco("buena", True), foco("mala", True), foco("mala", False)]
    por_zona = {"buena": {"precision": 0.8}, "mala": {"precision": 0.07}}
    assert entrenar.seleccionar(focos, por_zona) == [focos[0], focos[2]]
