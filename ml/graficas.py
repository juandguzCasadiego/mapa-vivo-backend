"""Charts of the analysis of coca by municipality.

    python ml/graficas.py

The notebook uses them too. Requires ml/requirements-notebook.txt.
"""

import json

import causas
import coca
import matplotlib.pyplot as plt
import numpy as np
import tendencias
from matplotlib.collections import PolyCollection
from matplotlib.figure import Figure
from matplotlib.patches import Patch

CARPETA = coca.DATOS.parent / "docs" / "coca"
TINTA, SUAVE, REJILLA, FONDO = "#1f1f1d", "#66645f", "#e4e2dc", "#fcfcfb"
ROSA, GRIS = "#a81c60", "#c9c6be"
FUENTE = "Source: SIMCI/Ministry of Justice (datos.gov.co). Totals by municipality: they do not point to any place inside it."
ESTILO = {
    "text.color": TINTA,
    "axes.edgecolor": REJILLA,
    "xtick.color": SUAVE,
    "ytick.color": SUAVE,
    "figure.facecolor": FONDO,
    "axes.facecolor": FONDO,
    "savefig.facecolor": FONDO,
}
CAMBIOS = [
    (-0.5, "#1c5cab", "Down more than 50%"),
    (-0.2, "#86b6ef", "Down 20 to 50%"),
    (0.2, "#cfcdc6", "Stable (±20%)"),
    (0.5, "#f0a08f", "Up 20 to 50%"),
    (1.0, "#d9503f", "Up 50 to 100%"),
    (np.inf, "#8f1f1a", "More than doubled"),
]
TENDENCIA = {"sube": "rising", "baja": "falling", "estable": "stable", "aparece": "new", "sin coca": "no coca"}
plt.rcParams.update(ESTILO)


def leer() -> tuple[dict, dict, dict, list]:
    """Trends, municipalities with coca, results of causas.py and boundaries."""
    abrir = lambda ruta: json.loads(ruta.read_text())  # noqa: E731
    municipios = {f["properties"]["codigo"]: f["properties"] for f in abrir(coca.DATOS / "coca.geojson")["features"]}
    return abrir(tendencias.SALIDA), municipios, abrir(causas.SALIDA), abrir(coca.LIMITES)["features"]


def miles(valor: float) -> str:
    return f"{valor:,.0f}"


def decimal(valor: float, cifras: int = 1) -> str:
    return f"{valor:.{cifras}f}"


def titular(figura: Figure, titulo: str, detalle: str, fuente: str = FUENTE) -> None:
    alto = figura.get_figheight()
    figura.text(0.04, 1 - 0.35 / alto, titulo, fontsize=16, weight="bold", va="top")
    figura.text(0.04, 1 - 0.78 / alto, detalle, fontsize=11, color=SUAVE, va="top")
    figura.text(0.04, 0.22 / alto, fuente, fontsize=9, color=SUAVE)


def limpiar(eje) -> None:
    for borde in eje.spines.values():
        borde.set_visible(False)
    eje.tick_params(length=0)
    eje.set_axisbelow(True)


def barras(eje, filas: list[tuple[str, float]], texto, destacar: str | None = None) -> None:
    nombres, valores = zip(*filas[::-1])
    eje.barh(nombres, valores, height=0.55, color=[ROSA if destacar in (None, n) else GRIS for n in nombres])
    for i, valor in enumerate(valores):
        eje.text(max(valor, 0) + max(valores) * 0.02, i, texto(valor), va="center", fontsize=11)
    limpiar(eje)
    eje.set_xticks([])
    eje.tick_params(labelsize=11, labelcolor=TINTA)


def pais(serie) -> Figure:
    total = serie.sum()
    figura = plt.figure(figsize=(11, 5.6))
    eje = figura.add_axes([0.08, 0.14, 0.86, 0.62])
    eje.plot(total.index, total, color=ROSA, lw=2.2, solid_capstyle="round")
    for ano, corre in ((2001, 10), (2012, -18), (2017, 10), (2020, -18), (2024, 10)):
        eje.plot(ano, total[ano], "o", color=ROSA, ms=7, mec=FONDO, mew=2)
        eje.annotate(f"{ano}: {miles(total[ano])}", (ano, total[ano]), (0, corre), textcoords="offset points", ha="left" if ano == 2001 else "center", fontsize=10.5)
    eje.set_ylim(0, 300_000)
    eje.set(xlim=(2000, 2025.4), xticks=[2005, 2010, 2015, 2020])
    eje.yaxis.set_major_formatter(lambda v, _: miles(v))
    eje.grid(axis="y", color=REJILLA, lw=0.8)
    limpiar(eje)
    veces = total[2024] / total[2012]
    titular(figura, f"Coca is {decimal(veces)} times what it was in 2012", "Hectares planted on December 31 of each year")
    return figura


def mapa_de_cambios(datos: dict, limites: list) -> Figure:
    figura = plt.figure(figsize=(11, 11.5))
    eje = figura.add_axes([0.02, 0.05, 0.96, 0.84])
    fondo, formas, colores = [], [], []
    for rasgo in limites:
        forma = rasgo["geometry"]
        partes = forma["coordinates"] if forma["type"] == "MultiPolygon" else [forma["coordinates"]]
        anillos = [np.array(p[0]) for p in partes]
        municipio = datos["municipios"].get(rasgo["properties"]["MPIO_CCNCT"])
        antes, ahora = (np.mean(municipio["serie"][-4:-1]), municipio["serie"][-1]) if municipio else (0, 0)
        if max(antes, ahora) < 20:
            fondo += anillos
            continue
        cambio = ahora / max(antes, 1) - 1
        formas += anillos
        colores += [next(c for tope, c, _ in CAMBIOS if cambio <= tope)] * len(anillos)
    eje.add_collection(PolyCollection(fondo, facecolor="#f1efe9", edgecolor="#e0ddd4", lw=0.3))
    eje.add_collection(PolyCollection(formas, facecolor=colores, edgecolor=FONDO, lw=0.5))
    eje.set(xlim=(-79.3, -66.7), ylim=(-4.4, 12.6), aspect=1)
    eje.axis("off")
    for nombre, *punto, x, y in (
        ("Tumaco", -78.5, 1.6, -79.2, 0.2),
        ("Tibú", -72.7, 8.7, -71.6, 9.3),
        ("El Tambo", -77.1, 2.4, -79.2, 3.5),
        ("Puerto Asís", -76.3, 0.5, -77.2, -1.1),
        ("Suárez", -76.75, 2.95, -79.2, 4.4),
        ("Solano", -73.0, 0.0, -72.4, -3),
    ):
        eje.annotate(nombre, punto, (x, y), fontsize=10.5, arrowprops={"arrowstyle": "-", "color": SUAVE, "lw": 0.8})
    claves = [Patch(color=c, label=n) for _, c, n in CAMBIOS] + [Patch(color="#f1efe9", label="Less than 20 hectares")]
    eje.legend(handles=claves, loc="upper right", frameon=False, fontsize=10.5, title="Change in 2024", title_fontsize=11, alignment="left")
    titular(figura, "Coca grows in Cauca and Nariño, and falls in much of Caquetá", "Hectares in 2024 against the average of 2021 to 2023, by municipality")
    return figura


def veinte_municipios(datos: dict, municipios: dict) -> Figure:
    todos = datos["municipios"]
    primeros = sorted((c for c in todos if c in municipios), key=lambda c: -todos[c]["serie"][-1])[:20]
    total = sum(m["serie"][-1] for m in todos.values())
    figura, ejes = plt.subplots(5, 4, figsize=(13, 14.5))
    figura.subplots_adjust(left=0.05, right=0.97, top=0.875, bottom=0.06, hspace=0.62, wspace=0.26)
    for eje, codigo in zip(ejes.flat, primeros):
        serie, (bajo, alto) = todos[codigo]["serie"], todos[codigo]["rango"]
        eje.plot(range(2001, 2001 + len(serie)), serie, color=ROSA, lw=2, solid_capstyle="round")
        eje.plot([2025.6] * 2, [bajo, alto], color="#8d8a83", lw=5, solid_capstyle="butt")
        eje.set(ylim=(0, max(*serie, alto) * 1.12), xlim=(2000.5, 2026.4), xticks=[2001, 2012, 2024])
        eje.set_yticks([v for v in eje.get_yticks() if 0 <= v <= eje.get_ylim()[1]][::2])
        eje.yaxis.set_major_formatter(lambda v, _: miles(v))
        eje.grid(axis="y", color=REJILLA, lw=0.8)
        limpiar(eje)
        eje.tick_params(labelsize=9)
        lugar = municipios[codigo]
        eje.set_title(lugar["municipio"].replace("San Andrés de ", ""), loc="left", fontsize=12, weight="bold", pad=19)
        eje.text(0, 1.045, f"{lugar['departamento']}, {miles(serie[-1])} ha, {TENDENCIA[todos[codigo]['tendencia']]}", transform=eje.transAxes, fontsize=9.5, color=SUAVE)
    parte = 100 * sum(todos[c]["serie"][-1] for c in primeros) / total
    titular(
        figura,
        f"Twenty municipalities hold {parte:.0f}% of the country's coca",
        "Hectares per year, 2001 to 2024. Each panel has its own scale. The gray bar is the likely range for 2025 (8 of every 10 cases)",
    )
    return figura


def proyeccion(resultado: dict) -> Figure:
    dicho = resultado["proyectar"]
    figura = plt.figure(figsize=(12, 5.4))
    filas = [("Same as last year", dicho["Same as last year"])]
    for juego, nota in (("Coca and its surroundings", ""), ("With the context", " + context")):
        filas += [(f"{n}{nota}", e) for n, e in dicho[juego].items()]
    eje = figura.add_axes([0.27, 0.13, 0.64, 0.66])
    barras(eje, [(n, 100 * e) for n, e in sorted(filas, key=lambda f: f[1])], lambda v: f"{decimal(v)}%", "Same as last year")
    titular(figura, "No model beats assuming that nothing changes", "Share of hectares misplaced when forecasting 2022, 2023 and 2024. Lower is better")
    return figura


def que_los_distingue(resultado: dict) -> Figure:
    dicho = resultado["distinguir"]
    figura = plt.figure(figsize=(12, 5.8))
    eje = figura.add_axes([0.34, 0.11, 0.58, 0.68])
    barras(eje, [(f["factor"], f["peso"]) for f in dicho["factores"] if f["peso"] >= 0.1], decimal)
    auc = decimal(dicho["auc"][dicho["modelo"]], 2)
    titular(
        figura,
        "Far from roads, large and more violent: what coca municipalities have in common",
        f"Points of accuracy (AUC) the model loses when each factor is shuffled. With all of them it scores {auc}, and chance would be 0.50",
        "These are associations, not causes. Sources: datos.gov.co (SIMCI, INVIAS, DNP, UPRA, Ministries of Education and Defense).",
    )
    return figura


def main() -> None:
    datos, municipios, resultado, limites = leer()
    serie = tendencias.leer_historia([r["properties"]["MPIO_CCNCT"] for r in limites])[0]
    CARPETA.mkdir(parents=True, exist_ok=True)
    for nombre, figura in {
        "coca_in_the_country": pais(serie),
        "coca_map_of_changes": mapa_de_cambios(datos, limites),
        "coca_20_municipalities": veinte_municipios(datos, municipios),
        "coca_what_the_model_says": proyeccion(resultado),
        "coca_what_sets_municipalities_apart": que_los_distingue(resultado),
    }.items():
        figura.savefig(CARPETA / f"{nombre}.png", dpi=125)
        plt.close(figura)


if __name__ == "__main__":
    main()
