import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import transform
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).parent.parent))

import candidatos  # noqa: E402
import colombia  # noqa: E402
import microsoft  # noqa: E402
from datos import BANDAS  # noqa: E402
from pasadas import PARCHE, Pasada, leer_parches, normalizar_parches  # noqa: E402

BASE = np.array([0.03, 0.05, 0.03, 0.35, 0.15, 0.07])
TECHO = np.array([0.16, 0.18, 0.2, 0.25, 0.3, 0.25])
HOY = datetime(2026, 12, 29, tzinfo=timezone.utc)


def test_ubica_los_33_territorios():
    deptos = candidatos.Departamentos()
    assert len(deptos.nombres) == 33
    lon = np.array([-74.08, -75.57, -70.2, -69.94, -81.71, -80.0])
    lat = np.array([4.65, 6.25, 1.25, -4.2, 12.55, 5.0])
    nombres = [deptos.nombres[n - 1] if n else None for n in deptos.de(lon, lat)]
    assert nombres == ["Bogotá", "Antioquia", "Vaupés", "Amazonas", "San Andrés y Providencia", None]


def test_incluye_las_islas_y_la_costa_sin_invadir_a_los_vecinos():
    lugares = {
        "Cayo Bolívar": (-81.4745, 12.4, "San Andrés y Providencia"),
        "Albuquerque": (-81.85, 12.17, "San Andrés y Providencia"),
        "Serrana": (-80.36, 14.29, "San Andrés y Providencia"),
        "Johnny Cay": (-81.69, 12.5995, "San Andrés y Providencia"),
        "Buenaventura": (-77.07, 3.89, "Valle del Cauca"),
        "Bahía Solano": (-77.4, 6.23, "Chocó"),
        "Gorgona": (-78.18, 2.97, "Cauca"),
        "Malpelo": (-81.606, 4.002, "Valle del Cauca"),
        "Islas del Rosario": (-75.75, 10.176, "Bolívar"),
        "Punta Gallinas": (-71.66, 12.455, "La Guajira"),
        "Jaqué, Panamá": (-78.16, 7.52, None),
        "La Palma, Panamá": (-78.14, 8.4, None),
        "San Lorenzo, Ecuador": (-78.83, 1.28, None),
        "Paraguaipoa, Venezuela": (-71.96, 11.35, None),
        "Castilletes, Venezuela": (-71.3, 11.8, None),
    }
    deptos = candidatos.Departamentos()
    lon, lat = (np.array([v[i] for v in lugares.values()]) for i in (0, 1))
    hallados = [deptos.nombres[n - 1] if n else None for n in deptos.de(lon, lat)]
    assert dict(zip(lugares, hallados)) == {k: v[2] for k, v in lugares.items()}


def test_mide_un_edificio_de_microsoft():
    lon, lat = -74.6395, -0.1689
    d = 10 / 111_195
    anillo = [[lon, lat], [lon + d, lat], [lon + d, lat + d], [lon, lat + d], [lon, lat]]
    linea = json.dumps({"type": "Feature", "properties": {"height": -1.0, "confidence": -1.0}, "geometry": {"type": "Polygon", "coordinates": [anillo]}})
    x, y, area, conf = microsoft.medir(linea)
    assert (round(x - lon - d / 2, 7), round(y - lat - d / 2, 7), conf) == (0, 0, -1)
    assert area == pytest.approx(100, abs=0.1)
    oeste, sur, este, norte = microsoft.caja_de("210")
    assert (oeste, este, norte) == (-90, -45, 0) and sur < -40


def test_une_las_dos_fuentes_sin_repetir():
    m = 1 / 111_195
    tabla = lambda xs, areas: pd.DataFrame({"lon": -74.6 + np.array(xs) * m, "lat": 0.0, "area": areas, "conf": 0.9})  # noqa: E731
    google = tabla([0, 300], [40, 40])
    # El primero ya lo tiene Google, los dos siguientes son pedazos del mismo techo y el último es una laguna.
    otra = tabla([12, 60, 900, 905, 2000], [44, 50, 17, 32, 9000])
    nuevos = candidatos.sin_repetir(google, otra)
    assert ((nuevos.lon + 74.6) / m).round().tolist() == [60, 905]


def test_los_vistos_en_foto_estan_en_su_departamento():
    vistos = pd.read_csv(candidatos.VISTOS)
    deptos = candidatos.Departamentos()
    assert [deptos.nombres[n - 1] for n in deptos.de(vistos.lon.to_numpy(), vistos.lat.to_numpy())] == vistos.departamento.tolist()
    assert not candidatos.protegido(vistos.lon.to_numpy(), vistos.lat.to_numpy()).any()


def test_junta_edificios_cercanos_y_descarta_los_caserios(monkeypatch):
    monkeypatch.setattr(candidatos, "GRUPO_MAXIMO", 5)
    m = 1 / 111_195
    par = [(0, 0), (30, 0)]
    # Cada uno está cerca del siguiente, aunque los extremos estén lejos entre sí.
    fila = [(5_000 + 90 * i, 0) for i in range(5)]
    seis = [(10_000 + 90 * i, 0) for i in range(6)]
    solo = [(15_000, 0)]
    barrio = [(20_000 + 20 * i, 20 * j) for i in range(5) for j in range(5)] + [(20_170, 0)]
    dudosos = [(25_000, 0), (25_020, 0)]
    xy = np.array(par + fila + seis + solo + barrio + dudosos)
    conf = np.where(xy[:, 0] >= 25_000, 0.66, 0.9)
    todos = pd.DataFrame({"lon": -75.5 + xy[:, 0] * m / np.cos(np.radians(6.5)), "lat": 6.5 + xy[:, 1] * m, "area": 40.0, "conf": conf})
    puntos = candidatos.a_esfera(todos.lon.to_numpy(), todos.lat.to_numpy())
    juntos = candidatos.grupos(todos, cKDTree(puntos), puntos, candidatos.Departamentos())
    assert sorted(juntos.edificios) == [2, 5]
    assert sorted(juntos.area) == [80, 200]


def test_no_da_grupos_protegidos_ni_muy_remotos():
    # Un par en Chiribiquete, uno perdido en Guainía y otro en Guainía con más gente cerca.
    pares = [(-72.8, 0.8), (-69.0, 2.5), (-68.0, 3.6)]
    lon = np.array([x + d for x, _ in pares for d in (0, 0.0002)] + [-68.0 + 0.01 * i for i in range(1, 7)])
    lat = np.array([y for _, y in pares for _ in (0, 1)] + [3.6] * 6)
    todos = pd.DataFrame({"lon": lon, "lat": lat, "area": 40.0, "conf": 0.9})
    puntos = candidatos.a_esfera(lon, lat)
    juntos = candidatos.grupos(todos, cKDTree(puntos), puntos, candidatos.Departamentos())
    assert juntos.lon.round(2).tolist() == [-68.0]


def test_guarda_los_grupos_por_zona(tmp_path, monkeypatch):
    monkeypatch.setattr(colombia, "GRUPOS", tmp_path / "grupos")
    monkeypatch.setattr(candidatos, "VISTOS", tmp_path / "vistos.csv")
    candidatos.VISTOS.write_text("lon,lat,departamento,edificios,foto\n-81.47443,12.40001,San Andrés y Providencia,3,2021-04-11\n")
    tabla = pd.DataFrame({"lon": [-75.1], "lat": [6.2], "departamento": ["Antioquia"], "edificios": [2], "area": [80.4]})
    colombia.guardar_grupos(tabla, HOY)
    assert json.loads((tmp_path / "grupos" / "-163_24.json").read_text()) == {"rows": [[-81.47443, 12.40001, 1, 3, None, "2021-04-11"]]}
    assert json.loads((tmp_path / "grupos" / "-151_12.json").read_text()) == {"rows": [[-75.1, 6.2, 0, 2, 80]]}
    assert json.loads((tmp_path / "grupos" / "indice.json").read_text())["departamentos"] == ["Antioquia", "San Andrés y Providencia"]


def test_el_segundo_intento_del_dia_no_hace_nada(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(colombia, "RESUMEN", tmp_path / "resumen.json")
    monkeypatch.setattr(colombia, "leer_tabla", lambda: pytest.fail("No debía leer la tabla"))
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    colombia.RESUMEN.write_text(json.dumps({"ultima_revision": {"dia": "2026-12-30"}}))
    # Las 6:37 p. m. en Bogotá ya son casi la medianoche en UTC.
    colombia.diario(datetime(2026, 12, 30, 23, 37, tzinfo=timezone.utc))
    assert "ya se hizo" in capsys.readouterr().out


def test_repasar_no_borra_una_fecha_mas_nueva():
    tabla = pd.DataFrame({"falsos": [0.5, np.nan], "revisado": ["2026-12-01", None], "visto": [None, None]}, dtype=object)
    tabla["falsos"] = tabla.falsos.astype(float)
    colombia.anotar(tabla, np.array([0, 1]), np.array([0.0, 0.01]), "2026-08-01")
    assert tabla.falsos.tolist() == [0.3, 0.01]
    assert tabla.revisado.tolist() == ["2026-12-01", "2026-08-01"]
    assert tabla.visto.tolist() == ["2026-08-01", "2026-08-01"]


def test_descarta_lo_protegido_y_lo_muy_remoto():
    # Un par cercano, uno solo cerca de otros en Antioquia, y uno perdido en la selva de Guainía.
    lon = np.array([-75.5, -75.5003, -75.49, -69.0, -70.0])
    lat = np.array([6.5, 6.5, 6.5, 2.5, -2.0])
    todos = pd.DataFrame({"lon": lon, "lat": lat, "area": 40.0, "conf": 0.9})
    puntos = candidatos.a_esfera(lon, lat)
    solos = candidatos.aislados(todos, cKDTree(puntos), puntos, candidatos.Departamentos())
    assert solos.lon.tolist() == [-75.49]


def test_reparte_en_todo_el_departamento_y_prefiere_la_selva():
    n = 400
    solos = pd.DataFrame(
        {
            "lon": np.r_[np.full(n, -75.05), -75.95],
            "lat": np.r_[np.linspace(6.01, 6.09, n), 6.55],
            "selva": np.r_[np.linspace(0, 1, n), 0.0],
            "conf": 0.9,
            "departamento": "Antioquia",
        }
    )
    elegidos = candidatos.repartir(solos, 10)
    assert len(elegidos) == 10
    assert -75.95 in elegidos.lon.tolist()
    assert elegidos.selva.nlargest(9).min() > 0.97


@pytest.fixture()
def pasada_falsa(tmp_path):
    """Una pasada pequeña con casas, terrenos vacíos y una franja de nubes."""

    def crear(semilla: int):
        azar = np.random.default_rng(semilla)
        lado, x0, y0 = 1200, 500_000 + semilla * 12_000, 700_000
        imagen = BASE[:, None, None] + azar.normal(0, 0.005, (6, lado, lado))
        casas, vacios = azar.integers(30, lado - 30, (2, 120, 2))
        for f, c in casas:
            imagen[:, f : f + 2, c : c + 2] = TECHO[:, None, None]
        clase = np.full((lado // 2, lado // 2), 4, np.uint8)
        clase[:, :100] = 9
        recursos = {}
        for i, banda in enumerate(BANDAS):
            paso = 20 if banda.startswith("swir") else 10
            datos = imagen[i, :: paso // 10, :: paso // 10]
            recursos[banda] = str(tmp_path / f"{semilla}-{banda}.tif")
            escribir(recursos[banda], (datos * 10_000).round().astype(np.uint16), x0, y0, paso)
        recursos["scl"] = str(tmp_path / f"{semilla}-scl.tif")
        escribir(recursos["scl"], clase, x0, y0, 20)
        puntos = np.r_[casas, vacios]
        lon, lat = transform("EPSG:32618", "EPSG:4326", x0 + puntos[:, 1] * 10 + 5, y0 - puntos[:, 0] * 10 - 5)
        pasada = Pasada(f"S{semilla}", f"C{semilla}", "2026-12-27", 10.0, recursos)
        return pasada, puntos, np.array(lon), np.array(lat)

    def escribir(ruta, datos, x0, y0, paso):
        perfil = dict(driver="GTiff", dtype=datos.dtype, count=1, height=datos.shape[0], width=datos.shape[1])
        with rasterio.open(
            ruta, "w", crs="EPSG:32618", transform=from_origin(x0, y0, paso, paso), tiled=True, blockxsize=256, blockysize=256, **perfil
        ) as destino:
            destino.write(datos, 1)

    return crear


def test_lee_solo_lo_despejado_y_centra_el_parche(pasada_falsa):
    pasada, puntos, lon, lat = pasada_falsa(1)
    indice, parches = leer_parches(pasada, lon, lat)
    assert 0 < len(indice) < len(puntos)
    assert puntos[indice, 1].min() > 200
    casas = indice < 120
    centro = parches[casas][:, 2, PARCHE // 2, PARCHE // 2]
    assert np.allclose(centro, TECHO[2], atol=1e-3)


def test_entrena_guarda_y_revisa_un_dia(pasada_falsa, tmp_path, monkeypatch):
    monkeypatch.setattr(colombia, "MODELO", tmp_path / "modelo")
    monkeypatch.setattr(colombia, "PLIEGUES", 3)
    parches, y, grupo = [], [], []
    for s in range(6):
        pasada, _, lon, lat = pasada_falsa(s)
        indice, p = leer_parches(pasada, lon, lat)
        parches.append(normalizar_parches(p, p[indice < 120]))
        y.append((indice < 120).astype(int))
        grupo += [s] * len(indice)
    conjunto, medidas, _ = colombia.entrenar_modelos(np.concatenate(parches), np.concatenate(y), np.array(grupo))
    assert medidas["Combinación"]["auc"] > 0.95, medidas
    conjunto.guardar()

    # Al día siguiente llega una pasada nueva y se usa el modelo guardado.
    for nombre in ("TABLA", "RESUMEN", "REVISADAS"):
        monkeypatch.setattr(colombia, nombre, tmp_path / getattr(colombia, nombre).name)
    monkeypatch.setattr(colombia, "DATOS", tmp_path)
    monkeypatch.setattr(colombia, "validar", lambda *a: None)
    pasada, puntos, lon, lat = pasada_falsa(7)
    tabla = pd.DataFrame({"id": range(1, 121), "lon": lon[:120], "lat": lat[:120], "departamento": "Meta", "area": 40, "vecino": 300, "selva": 0.9, "falsos": 0.5, "revisado": "2026-12-01", "visto": None})
    colombia.guardar(tabla, {"departamentos": {}}, HOY)
    colombia.REVISADAS.write_text('{"vieja": "2026-01-01"}')
    monkeypatch.setattr(colombia, "buscar_pasadas", lambda *a: [pasada])
    colombia.diario(HOY)
    despues = colombia.leer_tabla()
    nublado = puntos[:120, 1] < 180
    assert (despues.revisado[nublado] == "2026-12-01").all()
    al_dia = despues[despues.revisado == "2026-12-27"]
    assert len(al_dia) > 80 and (al_dia.falsos < 0.5).mean() > 0.9
    assert (al_dia.visto == "2026-12-27").mean() > 0.7
    # Los que nadie vio se buscan en otras pasadas del año, sin tocar los demás.
    sin_ver = despues.assign(falsos=despues.falsos.where(despues.id > 60))
    colombia.guardar(sin_ver, {"departamentos": {}}, HOY)
    colombia.completar(HOY)
    completa = colombia.leer_tabla()
    assert completa.falsos[:60].notna().sum() > 40
    assert completa.falsos[60:].equals(despues.falsos[60:])
    assert colombia.REVISADAS.read_text().split() == ["{", '"S7":', '"2026-12-27"', "}"]


def test_no_publica_datos_rotos():
    deptos = candidatos.Departamentos().nombres
    tabla = pd.DataFrame({"id": range(33), "lon": -75.0, "lat": 6.0, "departamento": deptos})
    colombia.validar(tabla, 33)
    with pytest.raises(AssertionError):
        colombia.validar(tabla, 34)
    with pytest.raises(AssertionError, match="protegido"):
        colombia.validar(tabla.assign(lon=-70.0, lat=-2.0))


def test_ampliar_conserva_la_historia():
    antes = pd.DataFrame({"lon": [-75.1], "lat": [6.2], "falsos": [0.01], "revisado": ["2026-12-25"], "visto": ["2026-12-25"], "muestra": [1]})
    solos = pd.DataFrame(
        {"lon": [-75.100001, -75.3], "lat": [6.200001, 6.4], "departamento": "Antioquia", "area": 40.4, "vecino": 300.2, "selva": 0.914, "fuente": "google"}
    )
    tabla = colombia.unir(antes, solos)
    assert tabla.id.tolist() == [1, 2]
    assert tabla.columns.tolist() == colombia.leer_tabla().columns.tolist()
    assert tabla.muestra.tolist() == [1, 1]
    # En un departamento con muchos edificios, los nuevos no entran a la muestra.
    muchos = pd.concat([solos] + [solos.tail(1).assign(lon=-75.3 - 0.01 * i) for i in range(1, 700)], ignore_index=True)
    assert colombia.unir(antes, muchos).muestra.sum() == 1
    assert np.isnan(tabla.falsos[0]) and tabla.falsos[1] == 0.01
    assert tabla.visto[1] == "2026-12-25"
