"""Qué distingue a los municipios con coca, y si ese contexto ayuda a proyectarla.

    python ml/causas.py

Son dos preguntas distintas. La primera compara municipios en 2024. La segunda proyecta el año
siguiente usando solo lo que ya se sabía. Ninguna prueba causas, solo asociaciones, y ninguna
sirve para señalar un lugar dentro de un municipio.
"""

import json

import coca
import contexto
import numpy as np
import pandas as pd
import tendencias
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

SALIDA = coca.DATOS / "coca-causas.json"
ASOCIACIONES = coca.DATOS / "coca-asociaciones.json"
CON_COCA_HA = 5
# What the map card shows, from the heaviest factor in the model to the lightest.
EN_LA_FICHA = ["via", "area", "homicidios", "mar", "cultivos", "pobreza"]
FACTORES = {
    "mar": "Distancia al mar",
    "frontera": "Distancia a la frontera",
    "via": "Distancia a una vía nacional",
    "area": "Tamaño del municipio",
    "pobreza": "Pobreza extrema (Sisbén)",
    "media": "Cobertura en educación media",
    "densidad": "Menores por km²",
    "homicidios": "Homicidios frente a la población menor",
    "cultivos": "Cultivos legales por km²",
    "cafe_cacao": "Café y cacao por km²",
}
# La pobreza del Sisbén es de 2022: usarla para proyectar años anteriores sería mirar el futuro.
PARA_PROYECTAR = ["via", "media", "densidad", "homicidios", "cultivos", "cafe_cacao"]


def leer_contexto() -> pd.DataFrame:
    crudo = pd.read_csv(contexto.SALIDA, dtype={"codigo": str}).set_index(["codigo", "ano"])
    tabla = crudo[["mar", "frontera", "via", "area", "pobreza", "media"]].copy()
    tabla["densidad"] = crudo.menores / crudo.area
    tabla["homicidios"] = 1000 * crudo.homicidios / crudo.menores
    # Sin reporte de café ni cacao se toma como cero, siempre que el municipio reporte algún cultivo.
    tabla["cultivos"] = crudo.cultivos / crudo.area
    tabla["cafe_cacao"] = crudo.cafe_cacao.fillna(crudo.cultivos * 0) / crudo.area
    return tabla


def corte(serie: pd.DataFrame, datos: pd.DataFrame, departamento: pd.Series, ano: int) -> pd.DataFrame:
    """Una fila por municipio, con el promedio de los últimos tres años."""
    reciente = datos[datos.index.get_level_values("ano").isin(range(ano - 2, ano + 1))]
    tabla = reciente.groupby(level="codigo").mean()
    tabla["hectareas"] = serie[ano]
    tabla["con_coca"] = tabla.hectareas >= CON_COCA_HA
    tabla["departamento"] = departamento
    return tabla


def clasificadores() -> dict:
    return {
        "Regresión logística": lambda: make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(alpha=3, max_iter=2000)),
        "Bosque aleatorio": lambda: make_pipeline(
            SimpleImputer(strategy="median"), RandomForestClassifier(500, min_samples_leaf=5, max_features=0.4, random_state=0, n_jobs=-1)
        ),
        "Árboles potenciados": lambda: HistGradientBoostingClassifier(
            max_iter=120, learning_rate=0.05, max_leaf_nodes=8, min_samples_leaf=20, l2_regularization=3, random_state=0
        ),
    }


def sin_factor(tabla: pd.DataFrame, factor: str, nombre: str, partes: int = 8) -> float:
    """Qué tan bien distingue el modelo si no conoce un factor."""
    x, y = columnas(tabla).drop(columns=factor), tabla.con_coca.to_numpy()
    dicho = np.zeros(len(tabla))
    for entreno, prueba in GroupKFold(partes).split(x, y, tabla.departamento):
        dicho[prueba] = clasificadores()[nombre]().fit(x.iloc[entreno], y[entreno]).predict_proba(x.iloc[prueba])[:, 1]
    return round(float(roc_auc_score(y, dicho)), 3)


def columnas(tabla: pd.DataFrame) -> pd.DataFrame:
    """Los factores en escala logarítmica, menos los que ya son porcentajes."""
    return tabla[list(FACTORES)].transform(lambda c: c if c.name in ("pobreza", "media") else np.log1p(c))


def distinguir(tabla: pd.DataFrame, partes: int = 8, vueltas: int = 10) -> dict:
    """Predice departamentos que el modelo no ha visto, para que no copie de los vecinos."""
    x, y = columnas(tabla), tabla.con_coca.to_numpy()
    dicho = {n: np.zeros(len(tabla)) for n in clasificadores()}
    azar = np.random.default_rng(0)
    caidas = {n: {f: [] for f in FACTORES} for n in dicho}
    for entreno, prueba in GroupKFold(partes).split(x, y, tabla.departamento):
        for nombre, crear in clasificadores().items():
            modelo = crear().fit(x.iloc[entreno], y[entreno])
            dicho[nombre][prueba] = modelo.predict_proba(x.iloc[prueba])[:, 1]
            if len(set(y[prueba])) < 2:
                continue
            base = roc_auc_score(y[prueba], dicho[nombre][prueba])
            for factor in FACTORES:
                for _ in range(vueltas):
                    revuelto = x.iloc[prueba].copy()
                    revuelto[factor] = azar.permutation(revuelto[factor].to_numpy())
                    caidas[nombre][factor].append(base - roc_auc_score(y[prueba], modelo.predict_proba(revuelto)[:, 1]))
    auc = {n: round(roc_auc_score(y, d), 3) for n, d in dicho.items()}
    precision = {n: round(average_precision_score(y, d), 3) for n, d in dicho.items()}
    mejor = max(auc, key=auc.get)
    logistica = clasificadores()["Regresión logística"]().fit(x, y)
    signo = dict(zip(FACTORES, logistica[-1].coef_[0]))
    factores = [
        {"factor": FACTORES[f], "clave": f, "peso": round(100 * float(np.mean(c)), 2), "coeficiente": round(float(signo[f]), 2)}
        for f, c in caidas[mejor].items()
    ]
    return {
        "auc": auc,
        "precision_media": precision,
        "al_azar": round(float(y.mean()), 3),
        "modelo": mejor,
        "factores": sorted(factores, key=lambda f: -f["peso"]),
    }


def comparar(tabla: pd.DataFrame) -> list[dict]:
    """El municipio típico con coca y sin coca."""
    medianas = tabla.groupby("con_coca")[list(FACTORES)].median()
    return [{"factor": n, "clave": f, "con_coca": round(float(medianas.loc[True, f]), 3), "sin_coca": round(float(medianas.loc[False, f]), 3)} for f, n in FACTORES.items()]


def asociaciones(tabla: pd.DataFrame, codigos: set[str]) -> dict:
    """The values of each municipality next to the typical ones with and without coca."""
    medianas = tabla.groupby("con_coca")[EN_LA_FICHA].median()
    elegidos = tabla.loc[tabla.index.isin(codigos), EN_LA_FICHA]
    return {
        "factores": [
            {"clave": f, "con_coca": round(float(medianas.loc[True, f]), 3), "sin_coca": round(float(medianas.loc[False, f]), 3)}
            for f in EN_LA_FICHA
        ],
        "municipios": {c: [None if pd.isna(v) else round(float(v), 3) for v in fila] for c, fila in zip(elegidos.index, elegidos.to_numpy())},
    }


def proyectar(historia: tuple, datos: pd.DataFrame, geo: pd.DataFrame) -> dict:
    """Repite la validación de tendencias.py con y sin el contexto del mismo año."""
    base = tendencias.ejemplos(*historia, geo)
    extra = datos[PARA_PROYECTAR].transform(lambda c: c if c.name == "media" else np.log1p(c)).add_prefix("ctx_")
    tabla = base.join(extra, on=["codigo", "ano"])
    juegos = {"Solo la coca y su entorno": list(tendencias.FACTORES), "Con el contexto": [*tendencias.FACTORES, *extra.columns]}
    partes = []
    for ano in tendencias.MEDIR:
        antes, prueba = tabla[tabla.ano < ano - 1], tabla[tabla.ano == ano - 1].copy()
        meta = np.log1p(antes.siguiente) - antes.nivel
        prueba["Igual al año anterior"] = np.expm1(prueba.nivel)
        for juego, cuales in juegos.items():
            for nombre, crear in tendencias.modelos().items():
                cambio = crear().fit(antes[cuales], meta).predict(prueba[cuales])
                prueba[f"{nombre}|{juego}"] = np.maximum(np.expm1(prueba.nivel + cambio), 0)
        partes.append(prueba)
    todo = pd.concat(partes)
    return {
        "Igual al año anterior": round(tendencias.error(todo.siguiente, todo["Igual al año anterior"]), 3),
        **{j: {n: round(tendencias.error(todo.siguiente, todo[f"{n}|{j}"]), 3) for n in tendencias.modelos()} for j in juegos},
    }


def main() -> dict:
    geo = tendencias.geografia(json.loads(coca.LIMITES.read_text()))
    historia = tendencias.leer_historia(geo.index)
    ano = int(historia[0].columns.max())
    datos = leer_contexto()
    tabla = corte(historia[0], datos, geo.departamento, ano)
    en_el_mapa = {r["properties"]["codigo"] for r in json.loads((coca.DATOS / "coca.geojson").read_text())["features"]}
    ficha = {"ano": ano, "minimo_ha": CON_COCA_HA, **asociaciones(tabla, en_el_mapa)}
    ASOCIACIONES.write_text(json.dumps(ficha, separators=(",", ":")) + "\n")
    distintos = distinguir(tabla)
    # La violencia puede ser consecuencia de la coca y no causa, así que se prueba también sin ella.
    distintos["auc_sin_homicidios"] = sin_factor(tabla, "homicidios", distintos["modelo"])
    resultado = {
        "ano": ano,
        "municipios": len(tabla),
        "con_coca": int(tabla.con_coca.sum()),
        "comparacion": comparar(tabla),
        "distinguir": distintos,
        "proyectar": proyectar(historia, datos, geo),
    }
    SALIDA.write_text(json.dumps(resultado, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(resultado, ensure_ascii=False, indent=1))
    return resultado


if __name__ == "__main__":
    main()
