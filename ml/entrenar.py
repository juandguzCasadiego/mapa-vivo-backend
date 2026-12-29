"""Entrena los modelos, mide qué tan bien generalizan y escribe los focos para el mapa."""

import json
import os
import time
from datetime import date
from pathlib import Path

import numpy as np
from rasterio.warp import transform
from scipy.ndimage import binary_dilation, label
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score
from sklearn.model_selection import GroupKFold

from datos import CELDA_PX, PIXEL_M, Escena, cargar_edificios, componer, contar_edificios
from modelos import SEMILLA, Parches, RedEntrenada, calibrar, mejor_umbral, modelos_de_tabla, umbral_preciso
from rasgos import normalizar, rasgos
from zonas import zonas_permitidas

SALIDA = Path(__file__).parent.parent / "data"
# Desde cuántos edificios una celda de 160 m cuenta como caserío.
EDIFICIOS_CASERIO = 4
VOTOS_MINIMOS = 3
# En un mapa molesta más una falsa alarma que un caserío sin marcar.
PRECISION_BUSCADA = 0.75
# Un grupo mayor a 1 km² ya es un pueblo o una ciudad.
CELDAS_MAXIMAS = 40
NEGATIVOS_POR_POSITIVO = 8
# Con menos precisión que esta en su zona, un foco sin edificios conocidos suele ser falso.
PRECISION_PARA_SOSPECHAS = 0.6
MAX_MUESTRAS_RED = 24_000
PLIEGUES = 5


def submuestra(y: np.ndarray, azar, maximo: int | None = None) -> np.ndarray:
    si, no = np.flatnonzero(y == 1), np.flatnonzero(y == 0)
    if maximo and len(si) > maximo // 3:
        si = azar.choice(si, maximo // 3, replace=False)
    tope = NEGATIVOS_POR_POSITIVO * max(len(si), 1)
    if maximo:
        tope = min(tope, maximo - len(si))
    no = azar.choice(no, min(len(no), tope), replace=False)
    return np.sort(np.concatenate([si, no]))


def cruzar(x, donde, conteo, grupo, imagenes):
    """Predice cada zona con modelos que nunca la vieron."""
    # Entre 1 y 3 edificios no es ni caserío ni terreno vacío: no se usa para entrenar ni medir.
    y = np.where(conteo >= EDIFICIOS_CASERIO, 1, np.where(conteo == 0, 0, -1))
    nombres = [*modelos_de_tabla(), "Red convolucional"]
    puntaje = {n: np.zeros(len(y), np.float32) for n in nombres}
    voto = {n: np.zeros(len(y), bool) for n in nombres}
    confianza = np.zeros(len(y), np.float32)
    publicar = np.zeros(len(y), bool)
    parches = Parches(imagenes)
    for vuelta, (resto, prueba) in enumerate(GroupKFold(min(PLIEGUES, len(set(grupo)))).split(x, y, grupo)):
        inicio = time.time()
        azar = np.random.default_rng(SEMILLA + vuelta)
        # Los umbrales se eligen con zonas de control, distintas a las de entrenamiento y a las de prueba.
        con_casos = [g for g in np.unique(grupo[resto]) if (y[resto][grupo[resto] == g] == 1).sum() >= 10]
        control_g = azar.choice(con_casos, max(1, len(con_casos) // 4), replace=False)
        control = resto[np.isin(grupo[resto], control_g) & (y[resto] >= 0)]
        entrena = resto[~np.isin(grupo[resto], control_g) & (y[resto] >= 0)]
        tabla = entrena[submuestra(y[entrena], azar)]
        en_control, en_prueba, votos = [], [], np.zeros(len(control), int)

        def usar(nombre, p_control, p_prueba):
            corte = mejor_umbral(y[control], p_control)
            puntaje[nombre][prueba] = p_prueba
            voto[nombre][prueba] = p_prueba >= corte
            votos[:] += p_control >= corte
            escala = calibrar(y[control], p_control)
            en_control.append(escala.predict(p_control))
            en_prueba.append(escala.predict(p_prueba))

        for nombre, modelo in modelos_de_tabla().items():
            modelo.fit(x[tabla], y[tabla])
            usar(nombre, modelo.predict_proba(x[control])[:, 1], modelo.predict_proba(x[prueba])[:, 1])
        para_red = entrena[submuestra(y[entrena], azar, MAX_MUESTRAS_RED)]
        revisar = control[submuestra(y[control], azar, 6000)]
        red = RedEntrenada(parches).fit(donde[para_red], y[para_red], donde[revisar], y[revisar])
        usar("Red convolucional", red.predict(donde[control]), red.predict(donde[prueba]))

        # Un foco necesita el acuerdo de varios modelos y una confianza media alta.
        junto = np.mean(en_control, axis=0)
        acuerdo = votos >= VOTOS_MINIMOS
        corte = umbral_preciso(y[control], np.where(acuerdo, junto, 0), PRECISION_BUSCADA)
        confianza[prueba] = np.mean(en_prueba, axis=0)
        votos_prueba = sum(v[prueba].astype(int) for v in voto.values())
        publicar[prueba] = (confianza[prueba] >= corte) & (votos_prueba >= VOTOS_MINIMOS)
        print(f"Pliegue {vuelta + 1}: {len(tabla)} muestras, corte {corte:.2f}, {time.time() - inicio:.0f} s", flush=True)
    return y, puntaje, voto, confianza, publicar


def medir(y, puntaje, voto, confianza, publicar) -> dict:
    sirve = y >= 0
    medidas = {}

    def anotar(nombre, p, v):
        medidas[nombre] = {
            "precision": round(float(precision_score(y[sirve], v[sirve], zero_division=0)), 3),
            "cobertura": round(float(recall_score(y[sirve], v[sirve], zero_division=0)), 3),
            "f1": round(float(f1_score(y[sirve], v[sirve], zero_division=0)), 3),
            "precision_media": round(float(average_precision_score(y[sirve], p[sirve])), 3),
        }

    for nombre in puntaje:
        anotar(nombre, puntaje[nombre], voto[nombre])
    anotar("Focos publicados", confianza, publicar)
    return medidas


def agrupar(escena: Escena, publicar, votos, confianza, conteo) -> list[dict]:
    """Une celdas vecinas en un foco."""
    grupos, total = label(publicar, structure=np.ones((3, 3)))
    paso = PIXEL_M * CELDA_PX
    focos = []
    for g in range(1, total + 1):
        dentro = grupos == g
        celdas = int(dentro.sum())
        if celdas > CELDAS_MAXIMAS:
            continue
        filas, columnas = np.nonzero(dentro)
        peso = confianza[dentro] + 1e-6
        este = escena.transform.c + (np.average(columnas, weights=peso) + 0.5) * paso
        norte = escena.transform.f - (np.average(filas, weights=peso) + 0.5) * paso
        lon, lat = transform(escena.crs, "EPSG:4326", [este], [norte])
        # Se mira una celda más allá, porque el borde del foco es aproximado.
        edificios = int(conteo[binary_dilation(dentro, np.ones((3, 3)))].sum())
        focos.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [round(lon[0], 4), round(lat[0], 4)]},
                "properties": {
                    "id": f"{escena.zona.nombre.split(',')[0]}-{g}",
                    "zona": escena.zona.nombre,
                    "confianza": round(float(confianza[dentro].max()), 2),
                    "modelos": int(votos[dentro].max()),
                    "edificios": edificios,
                    "nuevo": edificios == 0,
                    "hectareas": round(celdas * paso * paso / 10_000, 1),
                    "imagen": escena.fechas[-1],
                },
            }
        )
    return focos


def seleccionar(focos: list[dict], por_zona: dict) -> list[dict]:
    """Quita los focos sin confirmar de las zonas donde los modelos se equivocan mucho."""
    return [
        f
        for f in focos
        if not f["properties"]["nuevo"]
        or por_zona[f["properties"]["zona"]]["precision"] >= PRECISION_PARA_SOSPECHAS
    ]


def main() -> None:
    limite = int(os.environ.get("ZONAS") or 0) or None
    zonas = zonas_permitidas(limite)
    hoy = date.today()
    print(f"{len(zonas)} zonas. Edificios:", flush=True)
    edificios = cargar_edificios(zonas)
    escenas, xs, dondes, conteos, grupos = [], [], [], [], []
    for zona in zonas:
        inicio = time.time()
        try:
            escena = componer(zona, f"{hoy.year}-01-01", hoy.isoformat())
        except Exception as error:  # Una zona sin imágenes no debe detener las demás.
            print(f"{zona.nombre}: omitida, {error}", flush=True)
            continue
        conteo = contar_edificios(escena, edificios[zona.nombre])
        capas = normalizar(escena.imagen)
        escena.imagen = capas
        tabla = rasgos(capas)
        filas, columnas = conteo.shape
        completo = escena.valido.reshape(filas, CELDA_PX, columnas, CELDA_PX).mean((1, 3)) > 0.9
        f, c = np.nonzero(completo)
        indice = len(escenas)
        escenas.append((escena, conteo))
        xs.append(tabla[f, c])
        dondes.append(np.stack([np.full(len(f), indice), f, c], 1))
        conteos.append(conteo[f, c])
        grupos.append(np.full(len(f), indice))
        print(
            f"{zona.nombre}: {len(escena.fechas)} pasadas ({escena.fechas[0]} a {escena.fechas[-1]}), "
            f"{completo.mean():.0%} visible, {int((conteo >= EDIFICIOS_CASERIO).sum())} celdas con caserío, "
            f"{time.time() - inicio:.0f} s",
            flush=True,
        )
    x, donde = np.concatenate(xs), np.concatenate(dondes)
    conteo, grupo = np.concatenate(conteos), np.concatenate(grupos)
    y, puntaje, voto, confianza, publicar = cruzar(x, donde, conteo, grupo, [e.imagen for e, _ in escenas])
    medidas = medir(y, puntaje, voto, confianza, publicar)

    votos = sum(v.astype(np.int8) for v in voto.values())
    focos, por_zona = [], {}
    for indice, (escena, cuenta) in enumerate(escenas):
        aqui = grupo == indice
        mapa_publicar = np.zeros(cuenta.shape, bool)
        mapa_votos = np.zeros(cuenta.shape, np.int8)
        mapa_confianza = np.zeros(cuenta.shape)
        f, c = donde[aqui, 1], donde[aqui, 2]
        mapa_votos[f, c], mapa_confianza[f, c] = votos[aqui], confianza[aqui]
        mapa_publicar[f, c] = publicar[aqui]
        nuevos = agrupar(escena, mapa_publicar, mapa_votos, mapa_confianza, cuenta)
        focos += nuevos
        medible = aqui & (y >= 0)
        por_zona[escena.zona.nombre] = {
            "caserios_reales": int((y[aqui] == 1).sum()),
            "focos": len(nuevos),
            "sin_edificios_conocidos": sum(n["properties"]["nuevo"] for n in nuevos),
            "precision": round(float(precision_score(y[medible], publicar[medible], zero_division=0)), 3),
            "cobertura": round(float(recall_score(y[medible], publicar[medible], zero_division=0)), 3),
        }

    detectados = len(focos)
    focos = seleccionar(focos, por_zona)
    resumen = {
        "generado": hoy.isoformat(),
        "zonas": len(escenas),
        "celdas": int((y >= 0).sum()),
        "caserios_reales": int((y == 1).sum()),
        "focos_detectados": detectados,
        "focos": len(focos),
        "focos_nuevos": sum(f["properties"]["nuevo"] for f in focos),
        "modelos": medidas,
        "por_zona": por_zona,
    }
    print(json.dumps(resumen, ensure_ascii=False, indent=2), flush=True)
    SALIDA.mkdir(exist_ok=True)
    (SALIDA / "caserios-resumen.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2) + "\n")
    coleccion = {"type": "FeatureCollection", "features": focos}
    (SALIDA / "caserios.geojson").write_text(json.dumps(coleccion, ensure_ascii=False, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
