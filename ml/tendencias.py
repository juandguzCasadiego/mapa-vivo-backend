"""Trend of coca by municipality, forecast of the following year and factors that go with it.

    python ml/tendencias.py

Works only with published municipal totals. It uses no roofs or settlements, and it cannot
point to a place inside the municipality.
"""

import json
from collections import Counter

import candidatos
import coca
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ERRADICACION = "p72f-qcvk"
SALIDA = coca.DATOS / "coca-tendencias.json"
HISTORIA = coca.DATOS / "coca-historia.csv"
# Both control sources exist since this year.
PRIMER_ANO = 2010
# The first years choose the model. The last ones only measure it.
ELEGIR, MEDIR = range(2016, 2022), range(2022, 2025)
VECINOS = 6
FACTORES = {
    "nivel": "Coca the year before",
    "cambio1": "Change in the last year",
    "cambio3": "Change in the last three years",
    "maximo": "Highest level ever in the municipality",
    "anos": "Years with coca",
    "vecinos": "Coca in neighboring municipalities",
    "cambio_vecinos": "Change in neighboring municipalities",
    "nacional": "Change in the whole country",
    "erradicado": "Hectares eradicated",
    "destruidos": "Facilities destroyed",
    "mar": "Distance to the sea",
    "frontera": "Distance to the border",
    "area": "Size of the municipality",
}


def anillos(forma: dict) -> list:
    partes = forma["coordinates"] if forma["type"] == "MultiPolygon" else [forma["coordinates"]]
    return [a for p in partes for a in p]


def geografia(limites: dict) -> pd.DataFrame:
    """Center, area and distances to the sea and to the border, in kilometers."""
    lados: Counter = Counter()
    for r in limites["features"]:
        for anillo in anillos(r["geometry"]):
            lados.update(frozenset((tuple(a), tuple(b))) for a, b in zip(anillo, anillo[1:]) if a != b)
    # A side that belongs to a single municipality is the edge of the country: coast or border.
    borde = np.array([np.mean(list(lado), axis=0) for lado, veces in lados.items() if veces == 1])
    en_costa = np.zeros(len(borde), bool)
    for oeste, sur, este, norte in candidatos.COSTAS:
        en_costa |= (borde[:, 0] > oeste) & (borde[:, 0] < este) & (borde[:, 1] > sur) & (borde[:, 1] < norte)
    en_costa |= borde[:, 0] < -80
    filas = []
    for r in limites["features"]:
        mayor = np.array(max(anillos(r["geometry"]), key=len))
        filas.append((r["properties"]["MPIO_CCNCT"], *mayor[:-1].mean(axis=0), r["properties"]["MPIO_CNMBR"], r["properties"]["DPTO_CNMBR"]))
    tabla = pd.DataFrame(filas, columns=["codigo", "lon", "lat", "municipio", "departamento"]).set_index("codigo")
    centros = candidatos.a_esfera(tabla.lon.to_numpy(), tabla.lat.to_numpy())
    for nombre, cual in (("mar", en_costa), ("frontera", ~en_costa)):
        tabla[nombre] = cKDTree(candidatos.a_esfera(*borde[cual].T)).query(centros)[0] / 1000
    tabla["area"] = [area(r["geometry"]) for r in limites["features"]]
    return tabla


def area(forma: dict) -> float:
    partes = forma["coordinates"] if forma["type"] == "MultiPolygon" else [forma["coordinates"]]
    total = 0.0
    for parte in partes:
        for i, anillo in enumerate(parte):
            p = np.array(anillo)
            km = 111.2 * np.array([np.cos(np.radians(p[:, 1].mean())), 1])
            x, y = ((p - p[0]) * km).T
            total += (1 if i == 0 else -1) * abs(np.sum(x[:-1] * y[1:] - x[1:] * y[:-1])) / 2
    return total


def por_ano(filas: list[dict], codigos: pd.Index, anos: range) -> pd.DataFrame:
    tabla = pd.DataFrame(filas)
    tabla["codigo"] = tabla.cod_muni.str.zfill(5)
    cruzada = tabla.assign(ano=tabla.ano.astype(int), total=tabla.total.astype(float)).pivot_table(
        index="codigo", columns="ano", values="total", aggfunc="sum"
    )
    return cruzada.reindex(index=codigos, columns=list(anos)).fillna(0.0)


def guardar_historia(serie: pd.DataFrame, erradicado: pd.DataFrame, destruidos: pd.DataFrame) -> None:
    """The three series in one table, to repeat the analysis without downloading again."""
    partes = {"hectareas": serie.round(2), "erradicado": erradicado.round(2), "destruidos": destruidos}
    tabla = pd.DataFrame({n: t.rename_axis(columns="ano").stack() for n, t in partes.items()})
    # Municipalities that never had anything are left out: their absence means zero.
    activos = tabla.fillna(0).groupby(level=0).sum().sum(axis=1) > 0
    tabla[tabla.index.get_level_values(0).isin(activos.index[activos])].rename_axis(["codigo", "ano"]).to_csv(HISTORIA)


def leer_historia(codigos: pd.Index) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    tabla = pd.read_csv(HISTORIA, dtype={"codigo": str}).set_index(["codigo", "ano"])
    serie, *control = (tabla[c].unstack().reindex(codigos).fillna(0.0) for c in ("hectareas", "erradicado", "destruidos"))
    return serie, *(c.loc[:, PRIMER_ANO:] for c in control)


def ejemplos(serie: pd.DataFrame, erradicado: pd.DataFrame, destruidos: pd.DataFrame, geo: pd.DataFrame) -> pd.DataFrame:
    """One row per municipality and year. Everything the model sees is from that year or earlier."""
    log = np.log1p(serie)
    centros = candidatos.a_esfera(geo.lon.to_numpy(), geo.lat.to_numpy())
    # Municipalities without coca also count as neighbors.
    cerca = cKDTree(centros).query(centros, k=min(VECINOS + 1, len(geo)))[1][:, 1:]
    alrededor = pd.DataFrame(np.log1p(serie.to_numpy()[cerca].mean(axis=1)), index=serie.index, columns=serie.columns)
    nacional = np.log(serie.sum())
    partes = []
    for ano in range(PRIMER_ANO, serie.columns.max() + 1):
        partes.append(
            pd.DataFrame(
                {
                    "ano": ano,
                    "nivel": log[ano],
                    "cambio1": log[ano] - log[ano - 1],
                    "cambio3": log[ano] - log[ano - 3],
                    "maximo": log.loc[:, :ano].max(axis=1),
                    "anos": (serie.loc[:, :ano] > 0).sum(axis=1),
                    "vecinos": alrededor[ano],
                    "cambio_vecinos": alrededor[ano] - alrededor[ano - 1],
                    "nacional": nacional[ano] - nacional[ano - 1],
                    "erradicado": np.log1p(erradicado[ano]),
                    "destruidos": np.log1p(destruidos[ano]),
                    "mar": np.log1p(geo.mar),
                    "frontera": np.log1p(geo.frontera),
                    "area": np.log(geo.area),
                    "siguiente": serie[ano + 1] if ano + 1 in serie.columns else np.nan,
                }
            )
        )
    tabla = pd.concat(partes).reset_index(names="codigo")
    # A municipality enters once it has had coca.
    return tabla[tabla.maximo > 0].reset_index(drop=True)


def modelos() -> dict:
    return {
        "Ridge regression": lambda: make_pipeline(SimpleImputer(), StandardScaler(), Ridge(alpha=30)),
        "Random forest": lambda: RandomForestRegressor(400, min_samples_leaf=8, max_features=0.5, random_state=0, n_jobs=-1),
        "Boosted trees": lambda: HistGradientBoostingRegressor(
            max_iter=150, learning_rate=0.04, max_leaf_nodes=8, min_samples_leaf=25, l2_regularization=5, random_state=0
        ),
    }


def entrenar(crear, datos: pd.DataFrame):
    return crear().fit(datos[list(FACTORES)], np.log1p(datos.siguiente) - datos.nivel)


def predecir(modelo, datos: pd.DataFrame) -> np.ndarray:
    return np.maximum(np.expm1(datos.nivel + modelo.predict(datos[list(FACTORES)])), 0)


def error(real: pd.Series, dicho: np.ndarray) -> float:
    """Share of the hectares that was misplaced."""
    return float(np.abs(real - dicho).sum() / real.sum())


def validar(tabla: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """For each year, trains only on what came before and predicts."""
    partes, entrenados = [], {}
    for ano in [*ELEGIR, *MEDIR]:
        antes = tabla[tabla.ano < ano - 1]
        prueba = tabla[tabla.ano == ano - 1].copy()
        prueba["Same as last year"] = np.expm1(prueba.nivel)
        for nombre, crear in modelos().items():
            entrenados[nombre, ano] = entrenar(crear, antes)
            prueba[nombre] = predecir(entrenados[nombre, ano], prueba)
        prueba["Average of the models"] = prueba[list(modelos())].mean(axis=1)
        partes.append(prueba.assign(objetivo=ano))
    return pd.concat(partes, ignore_index=True), entrenados


def peso_de_factores(pruebas: pd.DataFrame, entrenados: dict) -> list[dict]:
    """How much worse the prediction gets when each factor is shuffled among municipalities."""
    azar = np.random.default_rng(0)
    pesos = dict.fromkeys(FACTORES, 0.0)
    casos = [(n, a) for n, a in entrenados]
    for nombre, ano in casos:
        datos = pruebas[pruebas.objetivo == ano]
        real = np.log1p(datos.siguiente) - datos.nivel
        base = np.abs(real - entrenados[nombre, ano].predict(datos[list(FACTORES)])).mean()
        for factor in FACTORES:
            for _ in range(5):
                revuelto = datos[list(FACTORES)].copy()
                revuelto[factor] = azar.permutation(revuelto[factor].to_numpy())
                peor = np.abs(real - entrenados[nombre, ano].predict(revuelto)).mean()
                pesos[factor] += (peor / base - 1) / 5 / len(casos)
    orden = sorted(pesos.items(), key=lambda p: -p[1])
    return [{"factor": FACTORES[f], "peso": round(100 * p, 1)} for f, p in orden]


def tramo(nivel: pd.Series) -> pd.Series:
    return pd.cut(np.expm1(nivel), [-1, 10, 100, 1000, np.inf], labels=False)


def tendencia(valores: list[float]) -> str:
    ahora, antes = valores[-1], float(np.mean(valores[-4:-1]))
    if ahora < 1:
        return "sin coca"
    if antes < 1:
        return "aparece"
    cambio = ahora / antes - 1
    return "sube" if cambio > 0.2 else "baja" if cambio < -0.2 else "estable"


def main() -> None:
    coca.main()
    cultivos = coca.traer(coca.SOCRATA.format(coca.CULTIVOS), **{"$limit": "5000"})
    ultimo = coca.ultimo_ano(cultivos)
    assert ultimo == MEDIR[-1], "There is a new year: ELEGIR and MEDIR should move"
    geo = geografia(json.loads(coca.LIMITES.read_text()))
    anos = range(2001, ultimo + 1)
    largo = [{"cod_muni": f["codmpio"], "ano": a, "total": f.get(f"_{a}") or 0} for f in cultivos for a in anos]
    serie = por_ano(largo, geo.index, anos)
    agrupar = "cod_muni,date_extract_y(fecha_hecho) as ano,sum(cantidad) as total"
    pedir = {"$select": agrupar, "$group": "cod_muni,ano", "$limit": "50000"}
    destruidos = por_ano(coca.traer(coca.SOCRATA.format(coca.INFRAESTRUCTURA), **pedir), geo.index, range(PRIMER_ANO, ultimo + 1))
    pedir["$where"] = "tipo_de_cultivo='COCA'"
    erradicado = por_ano(coca.traer(coca.SOCRATA.format(ERRADICACION), **pedir), geo.index, range(PRIMER_ANO, ultimo + 1))
    print("Hectares:", serie.sum().round().astype(int).to_dict())
    print("Eradicated:", erradicado.sum().round().astype(int).to_dict())

    guardar_historia(serie, erradicado, destruidos)
    tabla = ejemplos(serie, erradicado, destruidos, geo)
    pruebas, entrenados = validar(tabla)
    nombres = ["Same as last year", *modelos(), "Average of the models"]
    eleccion, medida = pruebas[pruebas.objetivo.isin(ELEGIR)], pruebas[pruebas.objetivo.isin(MEDIR)]
    al_elegir = {n: error(eleccion.siguiente, eleccion[n]) for n in nombres}
    elegido = min(al_elegir, key=al_elegir.get)
    errores = {n: round(error(medida.siguiente, medida[n]), 3) for n in nombres}
    acierta = {
        n: round(float((np.sign(medida[n] - np.expm1(medida.nivel)) == np.sign(medida.siguiente - np.expm1(medida.nivel)))[medida.nivel > np.log(11)].mean()), 3)
        for n in nombres[1:]
    }
    print("When choosing:", {n: round(e, 3) for n, e in al_elegir.items()}, "->", elegido)
    print("When measuring:", errores, "direction of change:", acierta)
    for ano in MEDIR:
        p = medida[medida.objetivo == ano]
        print(ano, "real", round(p.siguiente.sum()), "dicho", {n: round(p[n].sum()) for n in nombres})

    # The forecast uses everything known.
    hoy = tabla[tabla.ano == ultimo].copy()
    conocido = tabla[tabla.ano < ultimo]
    finales = {n: predecir(entrenar(c, conocido), hoy) for n, c in modelos().items()}
    finales["Average of the models"] = np.mean(list(finales.values()), axis=0)
    finales["Same as last year"] = np.expm1(hoy.nivel).to_numpy()
    hoy["proyeccion"] = finales[elegido]
    # The range comes from the errors the model really had in similar municipalities.
    residuo = np.log1p(pruebas.siguiente) - np.log1p(pruebas[elegido])
    rangos = residuo.groupby(tramo(pruebas.nivel)).quantile([0.1, 0.9]).unstack()
    tramos = tramo(hoy.nivel)
    for columna, cuantil in (("bajo", 0.1), ("alto", 0.9)):
        hoy[columna] = np.maximum(np.expm1(np.log1p(hoy.proyeccion) + tramos.map(rangos[cuantil]).astype(float)), 0)

    municipios = {}
    for f in hoy.itertuples():
        valores = serie.loc[f.codigo].round(1).tolist()
        if max(valores[-5:]) < 1:
            continue
        municipios[f.codigo] = {
            "serie": valores,
            "tendencia": tendencia(valores),
            "proyeccion": round(f.proyeccion, 1),
            "rango": [round(f.bajo, 1), round(f.alto, 1)],
            "erradicado": round(float(erradicado.loc[f.codigo, ultimo]), 1),
        }
    resumen = {
        "desde": 2001,
        "ano": ultimo,
        "modelo": elegido,
        "errores": errores,
        "sentido": acierta,
        "medido": [MEDIR[0], MEDIR[-1]],
        "factores": peso_de_factores(pruebas, entrenados),
        "tendencias": Counter(m["tendencia"] for m in municipios.values()),
    }
    print(json.dumps(resumen, ensure_ascii=False, indent=1))
    SALIDA.write_text(json.dumps({"resumen": resumen, "municipios": municipios}, ensure_ascii=False, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
