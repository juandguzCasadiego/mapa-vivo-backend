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
        {"municipio": "San Andrés de Tumaco", "departamento": "Valle del Cauca", "hectareas": 12.3, "antes": 10.0, "destruidos": 0},
        {"municipio": "Tibú", "departamento": "Valle del Cauca", "hectareas": 0, "antes": 0, "destruidos": 4},
    ]
    assert sin_mapa == ["99999"]
    # La isla que se vuelve un punto desaparece.
    assert len(rasgos[0]["geometry"]["coordinates"]) == 1
