import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import causas as c  # noqa: E402
import coca  # noqa: E402
import tendencias  # noqa: E402


@pytest.fixture(scope="module")
def real():
    geo = tendencias.geografia(json.loads(coca.LIMITES.read_text()))
    return geo, tendencias.leer_historia(geo.index), c.leer_contexto()


def test_el_corte_solo_usa_los_ultimos_tres_anos(real):
    geo, historia, datos = real
    cambiado = datos.copy()
    viejos = cambiado.index.get_level_values("ano") < 2022
    cambiado.loc[viejos, "homicidios"] = 999
    a, b = (c.corte(historia[0], d, geo.departamento, 2024) for d in (datos, cambiado))
    pd.testing.assert_frame_equal(a, b)
    assert len(a) == 1122 and a.con_coca.sum() == (historia[0][2024] >= c.CON_COCA_HA).sum()


def test_encuentra_el_factor_que_de_verdad_importa():
    azar = np.random.default_rng(0)
    tabla = pd.DataFrame(azar.gamma(2, 2, (400, len(c.FACTORES))), columns=list(c.FACTORES))
    tabla["con_coca"] = tabla.via > tabla.via.median()
    tabla["departamento"] = azar.integers(0, 12, 400)
    dicho = c.distinguir(tabla, partes=4, vueltas=2)
    assert dicho["factores"][0]["clave"] == "via"
    assert dicho["auc"][dicho["modelo"]] > 0.95
    assert c.sin_factor(tabla, "via", dicho["modelo"], partes=4) < 0.65


def test_la_pobreza_de_2022_no_entra_a_la_proyeccion():
    assert "pobreza" not in c.PARA_PROYECTAR


def test_associations_match_the_comparison(real):
    geo, historia, datos = real
    tabla = c.corte(historia[0], datos, geo.departamento, 2024)
    dicho = c.asociaciones(tabla, {"54810"})
    tipico = {f["clave"]: (f["con_coca"], f["sin_coca"]) for f in c.comparar(tabla)}
    assert {f["clave"]: (f["con_coca"], f["sin_coca"]) for f in dicho["factores"]} == {k: tipico[k] for k in c.EN_LA_FICHA}
    assert list(dicho["municipios"]) == ["54810"] and len(dicho["municipios"]["54810"]) == len(c.EN_LA_FICHA)
