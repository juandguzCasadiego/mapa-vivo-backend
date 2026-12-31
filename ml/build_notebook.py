"""Writes and runs notebooks/coca_by_municipality.ipynb.

    python ml/build_notebook.py

The text lives here so it can be reviewed as code. The main figures in the text are checked inside
the notebook: if the data changes and one of them stops being true, the run fails.
"""

from pathlib import Path

import nbformat
from nbclient import NotebookClient

ROOT = Path(__file__).parent.parent
NOTEBOOK = ROOT / "notebooks" / "coca_by_municipality.ipynb"

CELLS = [
    """# Coca by municipality in Colombia, 2001 to 2024

Three questions:

1. Where is it, and how has it changed?
2. Can the following year be forecast?
3. What sets municipalities with coca apart from the rest?

**Scope.** Everything is measured by municipality, with official figures that are already public. The analysis uses no roofs or settlements, and it cannot point to a village, a farm or a house.

**Summary**

- Coca went from 47,788 hectares in 2012 to 261,386 in 2024. Twenty municipalities hold 64%.
- No model forecasts better than assuming that next year will be the same. Adding poverty, roads or legal crops does not change that.
- The context does help to tell which municipalities have coca: they are farther from national roads, larger, and have more homicides.""",
    """## 1. Data

| Data | Source | Years |
|---|---|---|
| Hectares of coca | SIMCI, Ministry of Justice (`acs4-3wgp`) | 2001 to 2024 |
| Eradication and destroyed facilities | Ministry of Defense (`p72f-qcvk`, `s29y-2xjd`) | 2010 to 2024 |
| Homicides | Ministry of Defense (`m8fd-ahd9`) | 2010 to 2024 |
| Legal crops | UPRA and Ministry of Agriculture (`2pnw-mmge`, `uejq-wxrr`) | 2010 to 2024 |
| Upper secondary enrollment and people aged 5 to 16 | Ministry of Education (`nudc-7mev`) | 2011 to 2024 |
| Extreme poverty, group A of Sisbén IV | DNP (`hq2v-5umk`) | 2022 |
| National road network | INVIAS (`ie7y-asdn`) | current |
| Municipal boundaries | geoBoundaries, with DANE codes | current |

The codes are those of datos.gov.co. The downloads are in `ml/tendencias.py` and `ml/contexto.py`. This notebook only reads the tables they left in `data/`.""",
    ("""import json
import sys
import warnings
from pathlib import Path

ROOT = Path.cwd() if (Path.cwd() / "ml").exists() else Path.cwd().parent
sys.path.insert(0, str(ROOT / "ml"))
warnings.filterwarnings("ignore")

import causas
import coca
import graficas
import pandas as pd
import tendencias
from IPython.display import display

pd.options.display.float_format = "{:,.2f}".format
geo = tendencias.geografia(json.loads(coca.LIMITES.read_text()))
series, eradicated, destroyed = history = tendencias.leer_historia(geo.index)
context = causas.leer_contexto()
trends, municipalities, _, boundaries = graficas.leer()
print(f"{len(geo):,} municipalities, {series.columns.min()} to {series.columns.max()}")""",),
    """### Checks

The national total has to match the one published by the UN for 2024 (261,386 hectares in 180 municipalities). The table shows how complete each factor is.""",
    ("""assert round(series[2024].sum()) == 261_386
assert round(series[2012].sum()) == 47_788
assert (series[2024] > 0).sum() == 180
assert round(100 * series[2024].nlargest(20).sum() / series[2024].sum()) == 64
complete = context.groupby(level="ano").apply(lambda t: t.notna().mean() * 100)
complete = complete.loc[[2010, 2012, 2018, 2022, 2024]].T.rename(index=causas.FACTORES)
display(complete.rename_axis(columns="% with data in"))""",),
    """Two corrections worth knowing:

- In 2021 the Education table writes 7,740 people as 7.74. `contexto.py` restores the lost zeros.
- Toribío and Jambaló, in Cauca, and almost all the non-municipal areas of the Amazon have no Sisbén data. Their poverty is left empty, and the models use the typical value there.""",
    "## 2. Where it is and how it has changed",
    ("graficas.pais(series);",),
    """The series has two stages: it falls until 2012 and rises from then on, with a dip between 2018 and 2020.""",
    ("""by_department = series.groupby(geo.departamento).sum()
table = pd.DataFrame({
    "2012": by_department[2012],
    "2021 to 2023": by_department[[2021, 2022, 2023]].mean(axis=1),
    "2024": by_department[2024],
}).sort_values("2024", ascending=False).head(10)
table["Change (%)"] = 100 * (table["2024"] / table["2021 to 2023"] - 1)
display(table.rename(index=coca.nombre).rename_axis("Hectares").style.format("{:,.0f}"))""",),
    ("graficas.mapa_de_cambios(trends, boundaries);",),
    ("graficas.veinte_municipios(trends, municipalities);",),
    """## 3. Can the following year be forecast?

For each year from 2022 to 2024, the models train only on what came before and predict every municipality. The bar to beat is the simplest rule possible: nothing changes.

Two sets of data are tested:

- **Coca and its surroundings:** level, recent changes, neighbors, eradication, destroyed facilities, distance to the sea and to the border.
- **With the context:** the same plus roads, education, density, homicides and legal crops.

Poverty is left out on purpose. The data is from 2022, and using it to forecast 2022 would be looking into the future.""",
    ("""forecast = causas.proyectar(history, context, geo)
graficas.proyeccion({"proyectar": forecast})
rule = forecast["Same as last year"]
assert all(error > rule for group in list(forecast.values())[1:] for error in group.values())""",),
    """**No model beats the simple rule, with or without the context.** Social conditions change slowly, so they say where there is coca, but not when it will rise or fall.

That is why the map does not publish a machine learning forecast. It shows a range for 2025, taken from how far off the simple rule has been in similar municipalities.""",
    """## 4. What sets municipalities with coca apart?

This compares all 1,122 municipalities in 2024. "With coca" means at least 5 hectares. First, the typical municipality of each group:""",
    ("""now = causas.corte(series, context, geo.departamento, 2024)
print(int(now.con_coca.sum()), "municipalities with coca and", int((~now.con_coca).sum()), "without")
typical = pd.DataFrame(causas.comparar(now)).set_index("factor")[["con_coca", "sin_coca"]]
typical.columns = ["With coca (median)", "Without coca (median)"]
display(typical)""",),
    """Distances are in kilometers, size in km² and legal crops in hectares per km². Poverty is a fraction from 0 to 1 and education is a percentage. Homicides are measured against people aged 5 to 16, because that is the population published every year for every municipality. It is not the usual rate per 100,000 inhabitants.

### Associations one by one

How each factor moves with the hectares of coca, using Spearman's rank correlation. It goes from -1 to 1, and 0 means no relation. The first column covers the whole country and the second only the municipalities that have coca.""",
    ("""factors = list(causas.FACTORES)
with_coca = now[now.con_coca]
links = pd.DataFrame({
    "All municipalities": now[factors].corrwith(now.hectareas, method="spearman"),
    "Only those with coca": with_coca[factors].corrwith(with_coca.hectareas, method="spearman"),
}).rename(index=causas.FACTORES)
display(links.sort_values("All municipalities", key=abs, ascending=False))
strongest = links["All municipalities"].abs()
assert strongest.idxmax() == causas.FACTORES["area"] and strongest.max() < 0.45
assert links.loc[causas.FACTORES["pobreza"], "Only those with coca"] < 0.12""",),
    """No single factor explains it: even the strongest one, the size of the municipality, stays near 0.4. Across the country, coca goes with large municipalities, low school enrollment, distance from roads and more homicides.

Among the municipalities that already have coca, having more of it goes with being far from roads and close to the border, while poverty hardly matters.""",
    """### All the factors together

Now the models. Each one is tested on departments it has never seen. Otherwise it could just copy what happens in the municipality next door.""",
    ("""apart = causas.distinguir(now)
scores = pd.DataFrame({"AUC": apart["auc"], "Average precision": apart["precision_media"]})
display(scores.rename_axis("Model"))
print(f"Average precision by chance: {apart['al_azar']:.2f}")
graficas.que_los_distingue({"distinguir": apart});""",),
    """The best model ranks municipalities well. With an AUC near 0.9, given one with coca and one without, it picks the right one about 9 times out of 10.

Poverty weighs little in the model, even though it is higher where there is coca (47% against 36%). That does not mean it is unimportant: it goes together with roads, education and density, and the model already gets that information from them.

### What if violence is a consequence and not a cause?

Homicides may rise because there is coca. The test is repeated without them:""",
    ("""without_violence = causas.sin_factor(now, "homicidios", apart["modelo"])
with_violence = apart["auc"][apart["modelo"]]
print(f"AUC with homicides: {with_violence:.3f}. Without them: {without_violence:.3f}")
assert with_violence - without_violence < 0.03""",),
    """It barely changes. Geography and the other conditions are almost enough to tell them apart.

### The associations of one municipality

The map card shows this same table for each municipality. Change the code to look at another one.""",
    ("""code = "52835"  # Tumaco
card = json.loads(causas.ASOCIACIONES.read_text())
one = pd.DataFrame(card["factores"]).set_index("clave").rename(index=causas.FACTORES)
one.insert(0, coca.nombre(geo.municipio[code]), card["municipios"][code])
one.columns = [one.columns[0], "With coca (median)", "Without coca (median)"]
display(one.rename_axis("Factor"))""",),
    """## 5. Limits

- **These are associations, not causes.** Speaking of causes would require, for example, comparing municipalities before and after a new road.
- **Size helps by construction.** In a large municipality it is easier to add up 5 hectares.
- **Only national roads are included.** Rural roads, the ones farmers use, have no complete national record.
- **Roads and poverty are a snapshot,** not a series.
- **Important data is missing:** presence of armed groups, price of coca leaf, land titles and substitution programs.
- **It is an average of the municipality.** It does not describe the people who live there, and says nothing about any specific place.

## 6. How to repeat it

```
pip install -r ml/requirements-notebook.txt
python ml/tendencias.py        # downloads coca, eradication and destroyed facilities
python ml/contexto.py          # downloads poverty, roads, legal crops, education and homicides
python ml/causas.py            # repeats the analysis
python ml/graficas.py          # draws the images in docs/coca
python ml/build_notebook.py    # writes and runs this notebook
```""",
]


def main() -> None:
    notebook = nbformat.v4.new_notebook()
    for i, cell in enumerate(CELLS):
        new = nbformat.v4.new_code_cell(cell[0]) if isinstance(cell, tuple) else nbformat.v4.new_markdown_cell(cell)
        new.id = f"cell-{i:02d}"
        notebook.cells.append(new)
    notebook.metadata = {"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"}, "language_info": {"name": "python"}}
    text = nbformat.writes(notebook)
    assert not any(dash in text for dash in "\u2014\u2013"), "The text has long dashes"
    NotebookClient(notebook, timeout=1200, resources={"metadata": {"path": str(ROOT)}}).execute()
    for cell in notebook.cells:
        # Run times change every time and clutter the history.
        cell.metadata.pop("execution", None)
    NOTEBOOK.parent.mkdir(exist_ok=True)
    nbformat.write(notebook, NOTEBOOK)
    print(NOTEBOOK.relative_to(ROOT), f"{NOTEBOOK.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
