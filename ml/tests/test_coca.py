import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import coca  # noqa: E402


def cuadro(codigo, municipio):
    anillo = [[-78.0, 1.0], [-78.0, 1.1], [-77.9, 1.1], [-77.9, 1.0], [-78.0, 1.0]]
    diminuta = [[-78.5, 1.0], [-78.5, 1.0001], [-78.4999, 1.0], [-78.5, 1.0]]
    return {
        "properties": {"MPIO_CCNCT": codigo, "MPIO_CNMBR": municipio, "DPTO_CNMBR": "VALLE DEL CAUCA"},
        "geometry": {"type": "MultiPolygon", "coordinates": [[anillo], [diminuta]]},
    }


def test_une_los_datos_con_el_mapa():
    cultivos = [
        {"codmpio": "5001", "_2023": "10", "_2024": "12.34"},
        {"codmpio": "99999", "_2024": "5"},
        {"codmpio": "05002", "_2023": "8"},
    ]
    destruida = [{"cod_muni": "05003", "total": "4"}]
    limites = {"features": [cuadro("05001", "SAN ANDRÉS DE TUMACO"), cuadro("05002", "OTRO"), cuadro("05003", "TIBÚ")]}
    assert coca.ultimo_ano(cultivos) == 2024
    rasgos, sin_mapa = coca.unir(cultivos, destruida, limites, 2024)
    assert [r["properties"] for r in rasgos] == [
        {"codigo": "05001", "municipio": "San Andrés de Tumaco", "departamento": "Valle del Cauca", "hectareas": 12.3, "antes": 10.0, "destruidos": 0},
        {"codigo": "05003", "municipio": "Tibú", "departamento": "Valle del Cauca", "hectareas": 0, "antes": 0, "destruidos": 4},
    ]
    assert sin_mapa == ["99999"]
    # La isla que se vuelve un punto desaparece.
    assert len(rasgos[0]["geometry"]["coordinates"]) == 1


def contiene(forma, x, y):
    partes = forma["coordinates"] if forma["type"] == "MultiPolygon" else [forma["coordinates"]]
    dentro = False
    for anillo in (a for p in partes for a in p):
        for (x1, y1), (x2, y2) in zip(anillo, anillo[1:]):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                dentro = not dentro
    return dentro


def test_los_limites_estan_completos():
    limites = {r["properties"]["MPIO_CCNCT"]: r["geometry"] for r in json.loads(coca.LIMITES.read_text())["features"]}
    assert len(limites) == 1122
    # Pueblos y puntos rurales, para notar si a un municipio le falta una parte.
    lugares = {"52835": [(-78.60, 1.45), (-78.90, 1.60)], "54810": [(-72.735, 8.64)], "19256": [(-76.81, 2.45)],
               "86568": [(-76.497, 0.505)], "50711": [(-73.76, 3.12)], "91001": [(-69.94, -4.21)], "11001": [(-74.08, 4.61)]}
    for codigo, puntos in lugares.items():
        assert all(contiene(limites[codigo], x, y) for x, y in puntos), codigo
