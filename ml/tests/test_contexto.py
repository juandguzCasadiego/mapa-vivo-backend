import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import contexto as c  # noqa: E402


def test_pobreza_usa_el_factor_de_expansion():
    filas = pd.DataFrame({"cod_mpio": ["5001", "05001", "05002"], "grupo": ["A", "C", "B"], "personas": ["30", "70", "10"]})
    assert c.pobreza(filas).to_dict() == {"05001": 0.3, "05002": 0.0}


def test_mide_la_distancia_a_la_via_y_no_al_vertice():
    # Una vía recta de un grado, con vértices solo en las puntas.
    puntos = c.puntos_de_vias([{"multiline": {"coordinates": [[[-75.0, 5.0], [-74.0, 5.0]]]}}, {}])
    geo = pd.DataFrame({"lon": [-74.5], "lat": [5.1]}, index=["x"])
    assert c.distancia_a_via(geo, puntos)["x"] == pytest.approx(11.1, abs=0.2)


def test_lee_los_conteos_de_personas():
    casos = {"7.74": 7740, "7.740": 7740, "1.141.573": 1141573, "60506": 60506, "9.000": 9000, "850.0": 850, "2,1": 2100}
    assert {k: c.entero(k) for k in casos} == casos
    assert np.isnan(c.entero("nan"))


def test_suma_por_municipio_y_ano():
    filas = pd.DataFrame({"m": [5001.0, "05001", "05002"], "ano": ["2012", "2012", "2013"], "v": ["1.5", "2", None]})
    assert c.larga(filas, "m", "v", "dato").to_dict() == {("05001", 2012): 3.5}
    assert np.issubdtype(c.larga(filas, "m", "v", "dato").index.levels[1].dtype, np.integer)
