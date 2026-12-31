"""Social and economic context of each municipality, from open data.

    python ml/contexto.py

Leaves one row per municipality and year in data/contexto-municipios.csv. Everything is about the whole municipality.
"""

import json

import candidatos
import coca
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from tendencias import geografia

SALIDA = coca.DATOS / "contexto-municipios.csv"
SISBEN, VIAS, EDUCACION, HOMICIDIOS = "hq2v-5umk", "ie7y-asdn", "nudc-7mev", "m8fd-ahd9"
CULTIVOS_HASTA_2018, CULTIVOS_DESDE_2019 = "2pnw-mmge", "uejq-wxrr"
ANOS = range(2010, 2025)
PASO_VIA_GRADOS = 0.02


def consultar(fuente: str, **parametros: str) -> pd.DataFrame:
    pedir = {f"${clave}": valor for clave, valor in parametros.items()} | {"$limit": "100000"}
    filas = coca.traer(coca.SOCRATA.format(fuente), **pedir)
    assert 0 < len(filas) < 100_000, f"{fuente} came back empty or cut off"
    return pd.DataFrame(filas)


def pobreza(filas: pd.DataFrame) -> pd.Series:
    """Share of the people surveyed by Sisbén IV who are in group A, extreme poverty."""
    filas = filas.assign(codigo=filas.cod_mpio.str.zfill(5), personas=filas.personas.astype(float))
    total = filas.groupby("codigo").personas.sum()
    return (filas[filas.grupo == "A"].groupby("codigo").personas.sum().reindex(total.index, fill_value=0) / total).rename("pobreza")


def puntos_de_vias(vias: list[dict]) -> np.ndarray:
    """Points about every 2 km along the national road network."""
    puntos = []
    for via in vias:
        for linea in (via.get("multiline") or {}).get("coordinates", []):
            for a, b in zip(linea, linea[1:]):
                a, b = np.array(a[:2], float), np.array(b[:2], float)
                partes = max(int(np.ceil(np.abs(b - a).max() / PASO_VIA_GRADOS)), 1)
                puntos.extend(a + (b - a) * i / partes for i in range(partes + 1))
    return np.array(puntos)


def distancia_a_via(geo: pd.DataFrame, puntos: np.ndarray) -> pd.Series:
    arbol = cKDTree(candidatos.a_esfera(puntos[:, 0], puntos[:, 1]))
    return pd.Series(arbol.query(candidatos.a_esfera(geo.lon.to_numpy(), geo.lat.to_numpy()))[0] / 1000, index=geo.index)


def entero(texto: str | float) -> float:
    """Reads a count of people. In 2021 the source writes 7.740 as 7.74, without the last zero."""
    partes = str(texto).replace(",", ".").split(".")
    if not partes[0].isdigit():
        return np.nan
    if len(partes) == 1 or not partes[-1].strip("0"):
        return float("".join(partes[:-1] if len(partes) > 1 and len(partes[-1]) < 3 else partes))
    return float("".join(partes[:-1]) + partes[-1].ljust(3, "0"))


def sin_miles_perdidos(menores: pd.Series) -> pd.Series:
    """A 2.000 left as 2 by the source shows up because the municipality has a hundred times more in other years."""
    normal = menores.groupby(level="codigo").transform("median")
    return menores.where(~(menores < normal / 100), menores * 1000)


def larga(filas: pd.DataFrame, codigo: str, valor: str, nombre: str) -> pd.Series:
    """Series by municipality and year."""
    limpia = pd.DataFrame(
        {
            "codigo": filas[codigo].astype(str).str.split(".").str[0].str.zfill(5),
            "ano": pd.to_numeric(filas.ano, errors="coerce"),
            nombre: pd.to_numeric(filas[valor], errors="coerce"),
        }
    ).dropna()
    return limpia.astype({"ano": int}).groupby(["codigo", "ano"])[nombre].sum()


def cultivos_legales() -> pd.DataFrame:
    partes = []
    for fuente, codigo, area in (
        (CULTIVOS_HASTA_2018, "c_d_mun", "rea_sembrada_ha"),
        (CULTIVOS_DESDE_2019, "c_digo_dane_municipio", "rea_sembrada"),
    ):
        for nombre, donde in (("cultivos", "a_o >= 2010"), ("cafe_cacao", "a_o >= 2010 and upper(cultivo) in ('CAFE','CAFÉ','CACAO')")):
            filas = consultar(fuente, select=f"{codigo} as codigo,a_o as ano,sum({area}) as total", where=donde, group=f"{codigo},a_o")
            partes.append(larga(filas, "codigo", "total", nombre).reset_index().melt(["codigo", "ano"], var_name="dato"))
    return pd.concat(partes).pivot_table(index=["codigo", "ano"], columns="dato", values="value", aggfunc="sum")


def main() -> None:
    geo = geografia(json.loads(coca.LIMITES.read_text()))
    base = pd.MultiIndex.from_product([geo.index, ANOS], names=["codigo", "ano"]).to_frame(index=False).set_index(["codigo", "ano"])

    homicidios = consultar(HOMICIDIOS, select="cod_muni,date_extract_y(fecha_hecho) as ano,sum(cantidad) as total", where="fecha_hecho >= '2010-01-01T00:00:00'", group="cod_muni,ano")
    colegio = consultar(EDUCACION, select="a_o as ano,c_digo_municipio as codigo,poblaci_n_5_16 as menores,cobertura_neta_media as media")
    colegio["menores"] = colegio.menores.map(entero)
    tabla = base.join(larga(homicidios, "cod_muni", "total", "homicidios")).fillna({"homicidios": 0})
    tabla = tabla.join(larga(colegio, "codigo", "menores", "menores")).join(larga(colegio, "codigo", "media", "media")).join(cultivos_legales())

    tabla["menores"] = sin_miles_perdidos(tabla.menores)
    fijos = pd.DataFrame(
        {
            "pobreza": pobreza(consultar(SISBEN, select="cod_mpio,grupo,sum(fex) as personas", group="cod_mpio,grupo")),
            "via": distancia_a_via(geo, puntos_de_vias(consultar(VIAS, select="multiline").to_dict("records"))),
            "mar": geo.mar,
            "frontera": geo.frontera,
            "area": geo.area,
        }
    ).reindex(geo.index)
    tabla = tabla.join(fijos, on="codigo")

    print("Municipalities with data:", tabla.groupby("ano").count().to_string(), sep="\n")
    print(tabla.describe().round(2).to_string())
    assert tabla.pobreza.notna().mean() > 0.95 and tabla.via.notna().all()
    assert tabla.cultivos.xs(2023, level="ano").notna().mean() > 0.9
    assert tabla.media.dropna().between(0, 200).all()
    redondeo = {"pobreza": 4, "via": 1, "mar": 1, "frontera": 1, "area": 1, "media": 1, "cultivos": 0, "cafe_cacao": 0}
    tabla.round(redondeo).to_csv(SALIDA)


if __name__ == "__main__":
    main()
