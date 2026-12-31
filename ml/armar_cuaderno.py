"""Escribe y ejecuta cuadernos/coca_por_municipio.ipynb.

    python ml/armar_cuaderno.py

El texto vive aquí para poder revisarlo como código. Los números del texto se comprueban en el
mismo cuaderno: si los datos cambian y una frase deja de ser cierta, la ejecución falla.
"""

from pathlib import Path

import nbformat
from nbclient import NotebookClient

RAIZ = Path(__file__).parent.parent
CUADERNO = RAIZ / "cuadernos" / "coca_por_municipio.ipynb"

CELDAS = [
    """# La coca por municipio en Colombia, 2001 a 2024

Tres preguntas:

1. ¿Dónde está y cómo ha cambiado?
2. ¿Se puede proyectar el año siguiente?
3. ¿Qué distingue a los municipios con coca de los demás?

**Alcance.** Todo se mide por municipio, con cifras oficiales ya publicadas. El análisis no usa techos ni caseríos, y no permite señalar una vereda, una finca ni una casa.

**Resumen**

- La coca pasó de 47.788 hectáreas en 2012 a 261.386 en 2024. Veinte municipios tienen el 64 %.
- Ningún modelo proyecta mejor que suponer que el año siguiente será igual. Agregar pobreza, vías o cultivos legales no lo cambia.
- El contexto sí ayuda a distinguir qué municipios tienen coca: están más lejos de las vías nacionales, son más extensos y tienen más homicidios.""",
    """## 1. Datos

| Dato | Fuente | Años |
|---|---|---|
| Hectáreas de coca | SIMCI, Ministerio de Justicia (`acs4-3wgp`) | 2001 a 2024 |
| Erradicación e instalaciones destruidas | Ministerio de Defensa (`p72f-qcvk`, `s29y-2xjd`) | 2010 a 2024 |
| Homicidios | Ministerio de Defensa (`m8fd-ahd9`) | 2010 a 2024 |
| Cultivos legales | UPRA y Ministerio de Agricultura (`2pnw-mmge`, `uejq-wxrr`) | 2010 a 2024 |
| Educación media y población de 5 a 16 años | Ministerio de Educación (`nudc-7mev`) | 2011 a 2024 |
| Pobreza extrema, grupo A del Sisbén IV | DNP (`hq2v-5umk`) | 2022 |
| Red vial nacional | INVIAS (`ie7y-asdn`) | actual |
| Límites municipales | geoBoundaries, con códigos del DANE | actual |

Los códigos son los de datos.gov.co. Las descargas están en `ml/tendencias.py` y `ml/contexto.py`; este cuaderno solo lee las tablas que dejaron en `data/`.""",
    ("""import json
import sys
import warnings
from pathlib import Path

RAIZ = Path.cwd() if (Path.cwd() / "ml").exists() else Path.cwd().parent
sys.path.insert(0, str(RAIZ / "ml"))
warnings.filterwarnings("ignore")

import causas
import coca
import graficas
import pandas as pd
import tendencias
from IPython.display import display

def en_espanol(valor, decimales=2):
    # 1234.5 se escribe 1.234,50
    return f"{valor:,.{decimales}f}".translate(str.maketrans(",.", ".,"))


pd.options.display.float_format = en_espanol
geo = tendencias.geografia(json.loads(coca.LIMITES.read_text()))
serie, erradicado, destruidos = historia = tendencias.leer_historia(geo.index)
contexto = causas.leer_contexto()
datos, municipios, _, limites = graficas.leer()
print(len(geo), "municipios,", serie.columns.min(), "a", serie.columns.max())""",),
    """### Comprobaciones

La suma nacional tiene que coincidir con la que publica la ONU para 2024 (261.386 hectáreas en 180 municipios). También se mira qué tan completo está cada dato.""",
    ("""assert round(serie[2024].sum()) == 261_386
assert (serie[2024] > 0).sum() == 180
completo = contexto.groupby(level="ano").apply(lambda t: t.notna().mean() * 100)
completo = completo.loc[[2010, 2012, 2018, 2022, 2024]].T.rename(index=causas.FACTORES)
display(completo.rename_axis(columns="% con dato en"))""",),
    """Dos correcciones que conviene conocer:

- En 2021 la tabla de Educación escribe 7.740 menores como 7.74. `contexto.py` recupera los ceros.
- Toribío y Jambaló, en Cauca, y casi todas las áreas no municipalizadas de la Amazonia no tienen Sisbén. Quedan sin dato de pobreza, y los modelos usan ahí el valor típico.""",
    "## 2. Dónde está y cómo ha cambiado",
    ("graficas.pais(serie);",),
    """La serie tiene dos etapas: baja hasta 2012 y sube desde entonces, con una pausa entre 2018 y 2020.""",
    ("""por_departamento = serie.groupby(geo.departamento).sum()
tabla = pd.DataFrame({
    "2012": por_departamento[2012],
    "2021 a 2023": por_departamento[[2021, 2022, 2023]].mean(axis=1),
    "2024": por_departamento[2024],
}).sort_values("2024", ascending=False).head(10)
tabla["Cambio (%)"] = 100 * (tabla["2024"] / tabla["2021 a 2023"] - 1)
display(tabla.rename(index=coca.nombre).rename_axis("Hectáreas").style.format(lambda v: en_espanol(v, 0)))
assert tabla.index[0] == "NARIÑO\"""",),
    ("graficas.mapa_de_cambios(datos, limites);",),
    ("graficas.veinte_municipios(datos, municipios);",),
    """## 3. ¿Se puede proyectar el año siguiente?

Para cada año de 2022 a 2024 se entrena solo con lo anterior y se predice cada municipio. La vara es la regla más simple posible: que todo siga igual.

Se prueban dos juegos de datos:

- **Solo la coca y su entorno:** nivel, cambios recientes, vecinos, erradicación, instalaciones destruidas, distancia al mar y a la frontera.
- **Con el contexto:** lo anterior más vías, educación, densidad, homicidios y cultivos legales.

La pobreza queda por fuera a propósito. El dato es de 2022, y usarlo para proyectar 2022 sería mirar el futuro.""",
    ("""proyectado = causas.proyectar(historia, contexto, geo)
graficas.proyeccion({"proyectar": proyectado})
regla = proyectado["Igual al año anterior"]
assert all(error > regla for juego in list(proyectado.values())[1:] for error in juego.values())""",),
    """**Ningún modelo le gana a la regla simple, con contexto o sin él.** Los datos sociales cambian despacio, así que dicen dónde hay coca, pero no cuándo va a subir o bajar.

Por eso el mapa no publica una predicción de aprendizaje automático. Muestra un rango para 2025, sacado de cuánto se ha equivocado la regla simple en municipios parecidos.""",
    """## 4. ¿Qué distingue a los municipios con coca?

Aquí se comparan los 1.122 municipios en 2024. "Con coca" quiere decir al menos 5 hectáreas. Primero, el municipio típico de cada grupo:""",
    ("""ahora = causas.corte(serie, contexto, geo.departamento, 2024)
print(int(ahora.con_coca.sum()), "municipios con coca y", int((~ahora.con_coca).sum()), "sin coca")
tipico = pd.DataFrame(causas.comparar(ahora)).set_index("factor")[["con_coca", "sin_coca"]]
tipico.columns = ["Con coca (mediana)", "Sin coca (mediana)"]
display(tipico)""",),
    """Las distancias están en kilómetros, el tamaño en km², la pobreza es una fracción de 0 a 1 y la educación es un porcentaje. Los homicidios son por cada 1.000 personas de 5 a 16 años, porque es la población que se publica cada año para todos los municipios.

Ahora, los modelos. Cada uno se prueba en departamentos que no ha visto. Si no se hiciera así, bastaría con copiar lo que pasa en el municipio de al lado.""",
    ("""distintos = causas.distinguir(ahora)
notas = pd.DataFrame({"AUC": distintos["auc"], "Precisión media": distintos["precision_media"]})
display(notas.rename_axis("Modelo"))
print("Precisión media al azar:", en_espanol(distintos["al_azar"]))
graficas.que_los_distingue({"distinguir": distintos});""",),
    """El modelo ordena bien los municipios: con un AUC cercano a 0,9, si se toma uno con coca y uno sin coca, acierta cuál es cuál unas 9 de cada 10 veces.

La pobreza pesa poco en el modelo, aunque es mayor donde hay coca (47 % contra 36 %). No quiere decir que no importe: va de la mano con la distancia a las vías, la educación y la densidad, y el modelo ya recibe esa información por ahí.

### ¿Y si la violencia es consecuencia y no causa?

Los homicidios pueden subir porque hay coca. Se repite la prueba sin ese dato:""",
    ("""sin_violencia = causas.sin_factor(ahora, "homicidios", distintos["modelo"])
con_violencia = distintos["auc"][distintos["modelo"]]
print("AUC con homicidios:", en_espanol(con_violencia, 3), "Sin homicidios:", en_espanol(sin_violencia, 3))
assert con_violencia - sin_violencia < 0.03""",),
    """Casi no cambia. La geografía y las condiciones del municipio bastan para distinguirlos.

## 5. Límites

- **Son asociaciones, no causas.** Para hablar de causas haría falta, por ejemplo, comparar municipios antes y después de una vía nueva.
- **El tamaño ayuda por construcción.** En un municipio grande es más fácil sumar 5 hectáreas.
- **Las vías son solo las nacionales.** Las terciarias, que son las que usa el campo, no tienen un registro nacional completo.
- **La red vial y la pobreza son una foto,** no una serie.
- **Faltan datos importantes:** presencia de grupos armados, precio de la hoja, títulos de tierra y programas de sustitución.
- **Es un promedio del municipio.** No describe a las personas que viven en él, ni dice nada de un lugar concreto.

## 6. Cómo repetirlo

```
pip install -r ml/requirements-cuaderno.txt
python ml/tendencias.py        # descarga la coca, la erradicación y las instalaciones destruidas
python ml/contexto.py          # descarga pobreza, vías, cultivos legales, educación y homicidios
python ml/causas.py            # repite el análisis
python ml/graficas.py          # dibuja las imágenes de docs/coca
python ml/armar_cuaderno.py    # escribe y ejecuta este cuaderno
```""",
]


def main() -> None:
    cuaderno = nbformat.v4.new_notebook()
    for i, celda in enumerate(CELDAS):
        nueva = nbformat.v4.new_code_cell(celda[0]) if isinstance(celda, tuple) else nbformat.v4.new_markdown_cell(celda)
        nueva.id = f"celda-{i:02d}"
        cuaderno.cells.append(nueva)
    cuaderno.metadata = {"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"}, "language_info": {"name": "python"}}
    texto = nbformat.writes(cuaderno)
    assert not any(raya in texto for raya in "\u2014\u2013"), "El texto lleva rayas largas"
    NotebookClient(cuaderno, timeout=1200, resources={"metadata": {"path": str(RAIZ)}}).execute()
    for celda in cuaderno.cells:
        # Las horas de ejecución cambian cada vez y ensucian el historial.
        celda.metadata.pop("execution", None)
    CUADERNO.parent.mkdir(exist_ok=True)
    nbformat.write(cuaderno, CUADERNO)
    print(CUADERNO.relative_to(RAIZ), f"{CUADERNO.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
