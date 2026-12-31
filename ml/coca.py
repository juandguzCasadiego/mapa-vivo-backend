"""Coca and destroyed infrastructure by municipality, from official data.

    python ml/coca.py

The data is about the whole municipality. It says nothing about a village, a farm or a house.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import requests

DATOS = Path(__file__).parent.parent / "data"
SOCRATA = "https://www.datos.gov.co/resource/{}.json"
CULTIVOS, INFRAESTRUCTURA = "acs4-3wgp", "s29y-2xjd"
# Simplified geoBoundaries boundaries (CC BY 4.0), with DANE codes.
LIMITES = Path(__file__).parent / "insumos" / "municipios.geojson"
MENORES = {"de", "del", "la", "las", "los", "el", "y"}


def traer(url: str, **parametros: str) -> list[dict]:
    respuesta = requests.get(url, params=parametros, timeout=120)
    respuesta.raise_for_status()
    return respuesta.json()


def nombre(texto: str) -> str:
    palabras = texto.strip().lower().split()
    return " ".join(p if i and p in MENORES else p[:1].upper() + p[1:] for i, p in enumerate(palabras))


def ultimo_ano(filas: list[dict]) -> int:
    return max(int(c[1:]) for f in filas for c in f if c.startswith("_") and c[1:].isdigit())


def redondear(coordenadas: list) -> list:
    if isinstance(coordenadas[0], (int, float)):
        return [round(coordenadas[0], 3), round(coordenadas[1], 3)]
    if isinstance(coordenadas[0][0], (int, float)):
        puntos = [redondear(p) for p in coordenadas]
        return [p for i, p in enumerate(puntos) if i == 0 or p != puntos[i - 1]]
    # After rounding, a tiny island may be left without area.
    return [r for r in map(redondear, coordenadas) if r and (isinstance(r[0][0], list) or len(r) >= 4)]


def unir(cultivos: list[dict], destruida: list[dict], limites: dict, ano: int) -> tuple[list[dict], list[str]]:
    hectareas = {f["codmpio"].zfill(5): (float(f.get(f"_{ano}") or 0), float(f.get(f"_{ano - 1}") or 0)) for f in cultivos}
    laboratorios = {f["cod_muni"].zfill(5): int(float(f["total"])) for f in destruida}
    rasgos, con_mapa = [], set()
    for r in limites["features"]:
        codigo = r["properties"]["MPIO_CCNCT"]
        ahora, antes = hectareas.get(codigo, (0.0, 0.0))
        destruidos = laboratorios.get(codigo, 0)
        con_mapa.add(codigo)
        if ahora == 0 and destruidos == 0:
            continue
        propiedades = {
            "codigo": codigo,
            "municipio": nombre(r["properties"]["MPIO_CNMBR"]),
            "departamento": nombre(r["properties"]["DPTO_CNMBR"]),
            "hectareas": round(ahora, 1),
            "antes": round(antes, 1),
            "destruidos": destruidos,
        }
        forma = {"type": r["geometry"]["type"], "coordinates": redondear(r["geometry"]["coordinates"])}
        rasgos.append({"type": "Feature", "properties": propiedades, "geometry": forma})
    con_dato = {c for c, (a, _) in hectareas.items() if a > 0} | {c for c, n in laboratorios.items() if n > 0}
    return rasgos, sorted(con_dato - con_mapa)


def main() -> None:
    cultivos = traer(SOCRATA.format(CULTIVOS), **{"$limit": "5000"})
    ano = ultimo_ano(cultivos)
    destruida = traer(
        SOCRATA.format(INFRAESTRUCTURA),
        **{
            "$select": "cod_muni,sum(cantidad) as total",
            "$where": f"fecha_hecho between '{ano}-01-01T00:00:00' and '{ano}-12-31T23:59:59'",
            "$group": "cod_muni",
            "$limit": "5000",
        },
    )
    rasgos, sin_mapa = unir(cultivos, destruida, json.loads(LIMITES.read_text()), ano)
    total = sum(float(f.get(f"_{ano}") or 0) for f in cultivos)
    en_mapa = sum(r["properties"]["hectareas"] for r in rasgos)
    print(f"{ano}: {total:.0f} ha in the source, {en_mapa:.0f} on the map, without boundary: {sin_mapa}")
    assert en_mapa >= 0.99 * total, "Municipalities are missing from the map"
    resumen = {
        "ano": ano,
        "hectareas": round(total),
        "municipios": sum(r["properties"]["hectareas"] > 0 for r in rasgos),
        "destruidos": sum(int(float(f["total"])) for f in destruida),
        "actualizado": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    print(resumen)
    for r in sorted(rasgos, key=lambda r: -r["properties"]["hectareas"])[:10]:
        print("  ", r["properties"])
    (DATOS / "coca-resumen.json").write_text(json.dumps(resumen, indent=2) + "\n")
    mapa = {"type": "FeatureCollection", "features": rasgos}
    (DATOS / "coca.geojson").write_text(json.dumps(mapa, ensure_ascii=False, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
