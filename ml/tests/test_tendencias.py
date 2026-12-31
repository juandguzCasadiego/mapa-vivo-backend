import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import coca  # noqa: E402
import tendencias as t  # noqa: E402


@pytest.fixture(scope="module")
def geo():
    return t.geografia(json.loads(coca.LIMITES.read_text()))


def test_mide_las_distancias(geo):
    # Tumaco da al mar, Leticia a la frontera, y Bogotá está lejos de los dos.
    assert geo.mar["52835"] < 45 and geo.frontera["91001"] < 45
    assert geo.mar["91001"] > 700 and geo.mar["11001"] > 250 and geo.frontera["11001"] > 250
    assert geo.frontera["54810"] < 40
    assert geo.area["52835"] == pytest.approx(3612, rel=0.03)


def test_no_mira_el_futuro(geo):
    azar = np.random.default_rng(1)
    anos = range(2001, 2025)
    serie = pd.DataFrame(azar.gamma(1, 200, (len(geo), 24)), index=geo.index, columns=list(anos))
    control = pd.DataFrame(1.0, index=geo.index, columns=list(range(2010, 2025)))
    cambiada = serie.copy()
    cambiada[[2021, 2022, 2023, 2024]] *= 50
    a, b = (t.ejemplos(s, control, control, geo) for s in (serie, cambiada))
    columnas = ["codigo", *t.FACTORES]
    pd.testing.assert_frame_equal(a.loc[a.ano <= 2020, columnas], b.loc[b.ano <= 2020, columnas])
    assert a[a.ano == 2024].siguiente.isna().all()


def test_la_historia_se_lee_igual_que_se_guarda(tmp_path, monkeypatch, geo):
    monkeypatch.setattr(t, "HISTORIA", tmp_path / "historia.csv")
    serie = pd.DataFrame(0.0, index=geo.index, columns=list(range(2001, 2025)))
    control = pd.DataFrame(0.0, index=geo.index, columns=list(range(2010, 2025)))
    serie.loc["52835", 2005], control.loc["54810", 2012] = 7.5, 3
    t.guardar_historia(serie, control, control)
    vuelta = t.leer_historia(geo.index)
    assert vuelta[0].to_numpy().tolist() == serie.to_numpy().tolist()
    assert vuelta[1].shape == control.shape and vuelta[2].loc["54810", 2012] == 3


def test_describe_la_tendencia():
    assert t.tendencia([0, 0, 0, 50]) == "aparece"
    assert t.tendencia([100, 100, 100, 130]) == "sube"
    assert t.tendencia([100, 100, 100, 70]) == "baja"
    assert t.tendencia([100, 100, 100, 110]) == "estable"
    assert t.tendencia([100, 100, 100, 0]) == "sin coca"
