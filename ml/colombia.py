"""Edificios solos en cada departamento de Colombia.

    python ml/colombia.py entrenar   busca los edificios y entrena los modelos (una vez)
    python ml/colombia.py ampliar    trae todos los edificios solos, los grupos pequeños y revisa los que falten
    python ml/colombia.py mirar      muestra qué hay en los datos de Google cerca de unos puntos (LUGARES="lon,lat lon,lat")
    python ml/colombia.py completar  busca más pasadas para los edificios que nadie ha visto
    python ml/colombia.py repasar    vuelve a revisar todos los edificios con otra imagen
    python ml/colombia.py diario     revisa las pasadas nuevas del satélite (todos los días)
"""

import json
import os
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import torch
from scipy.spatial import cKDTree
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

import candidatos
import microsoft
from modelos import SEMILLA, Red, RedEntrenada
from pasadas import PUNTOS_MINIMOS, Pasada, buscar_pasadas, leer_parches, normalizar_parches, rasgos_parche, ubicar

DATOS = Path(__file__).parent.parent / "data"
MODELO = Path(__file__).parent / "modelo"
TABLA, RESUMEN, REVISADAS = DATOS / "colombia.csv", DATOS / "colombia-resumen.json", DATOS / "colombia-pasadas.json"
GRUPOS = DATOS / "grupos"
GRADOS_POR_ARCHIVO = 0.5
BOGOTA = timezone(timedelta(hours=-5))
# Parte de los terrenos vacíos que alcanza una señal igual por casualidad.
FALSOS_ALTA, FALSOS_MEDIA = 0.02, 0.15
# La señal nueva pesa menos que la historia, para que un mal día no borre un edificio.
PESO_NUEVO = 0.4
DIAS_BUSQUEDA = 6
MINUTOS_DIARIOS = 25
PASADAS_PARA_COMPLETAR = 14
MINUTOS_PARA_COMPLETAR = 270
# Cuando ya se vio casi todo un cuadro, no vale la pena bajar otra pasada por unos pocos.
CASI_TODO = 0.03
LOTE = 3000
PASADAS_POR_CUADRO = 3
PLIEGUES = 5
VACIOS_POR_EDIFICIO = 2
MAX_MUESTRAS_RED = 30_000


class Memoria:
    """Da los parches por su número, como espera la red."""

    def __init__(self, parches: np.ndarray):
        self.parches = parches

    def tomar(self, indices: np.ndarray) -> np.ndarray:
        return self.parches[indices].astype(np.float32)


def modelos_de_tabla() -> dict:
    return {
        "Regresión logística": make_pipeline(StandardScaler(), LogisticRegression(max_iter=600, C=0.1)),
        "Bosque aleatorio": RandomForestClassifier(
            150, min_samples_leaf=20, max_samples=0.5, n_jobs=-1, random_state=SEMILLA
        ),
        "Árboles potenciados": HistGradientBoostingClassifier(
            max_iter=250, learning_rate=0.06, l2_regularization=1.0, random_state=SEMILLA
        ),
    }


def rango(ordenados: np.ndarray, p: np.ndarray) -> np.ndarray:
    return np.searchsorted(ordenados, p, side="left") / len(ordenados)


class Conjunto:
    """Los cuatro modelos juntos. Dice qué tan raro sería ver esa señal en un terreno vacío."""

    def __init__(self, tablas: dict, red: RedEntrenada, vacios: dict[str, np.ndarray], junto: np.ndarray):
        self.tablas, self.red, self.vacios, self.junto = tablas, red, vacios, junto

    def puntajes(self, parches: np.ndarray) -> dict[str, np.ndarray]:
        x = rasgos_parche(parches)
        salida = {n: m.predict_proba(x)[:, 1] for n, m in self.tablas.items()}
        self.red.parches = Memoria(parches)
        salida["Red convolucional"] = self.red.predict(np.arange(len(parches)))
        return salida

    def falsos(self, parches: np.ndarray) -> np.ndarray:
        puntajes = self.puntajes(parches)
        medio = np.mean([rango(self.vacios[n], p) for n, p in puntajes.items()], axis=0)
        return 1 - rango(self.junto, medio)

    def guardar(self) -> None:
        MODELO.mkdir(exist_ok=True)
        joblib.dump({"tablas": self.tablas, "vacios": self.vacios, "junto": self.junto}, MODELO / "tablas.joblib", compress=5)
        torch.save({"pesos": self.red.red.state_dict(), "media": torch.from_numpy(self.red.media), "desvio": torch.from_numpy(self.red.desvio)}, MODELO / "red.pt")

    @classmethod
    def cargar(cls) -> "Conjunto":
        tablas = joblib.load(MODELO / "tablas.joblib")
        guardado = torch.load(MODELO / "red.pt", weights_only=True)
        red = RedEntrenada(None)
        red.media, red.desvio = guardado["media"].numpy(), guardado["desvio"].numpy()
        red.red = Red(red.media.shape[1])
        red.red.load_state_dict(guardado["pesos"])
        return cls(tablas["tablas"], red, tablas["vacios"], tablas["junto"])


def evaluar(conjunto: Conjunto, parches: np.ndarray, cuales: np.ndarray, turno: threading.Lock) -> np.ndarray:
    """Falsos de los parches elegidos, por lotes para no llenar la memoria."""
    paso = max(1, len(parches) // LOTE)
    referencia = parches[::paso]
    partes = []
    for i in range(0, len(cuales), LOTE):
        normal = normalizar_parches(parches[cuales[i : i + LOTE]], referencia)
        with turno:
            partes.append(conjunto.falsos(normal))
    return np.concatenate(partes) if partes else np.empty(0)


def nivel(falsos: float) -> str:
    if np.isnan(falsos):
        return "sin revisar"
    return "alta" if falsos <= FALSOS_ALTA else "media" if falsos <= FALSOS_MEDIA else "baja"


def reunir_muestras(edificios: pd.DataFrame, vacios: pd.DataFrame, pasadas: list[Pasada]):
    """Lee las pasadas más despejadas de cada cuadro hasta ver casi todos sus edificios."""
    lon = np.concatenate([edificios.lon, vacios.lon])
    lat = np.concatenate([edificios.lat, vacios.lat])
    por_cuadro: dict[str, list[Pasada]] = {}
    for pasada in sorted(pasadas, key=lambda p: p.nubes):
        por_cuadro.setdefault(pasada.cuadro, []).append(pasada)

    def leer_cuadro(cuadro: str):
        visto, partes = np.zeros(len(lon), bool), []
        for pasada in por_cuadro[cuadro][:PASADAS_POR_CUADRO]:
            try:
                indice, parches = leer_parches(pasada, lon, lat)
            except Exception as error:  # Un archivo dañado no debe detener las demás.
                print(f"  {pasada.id}: {error}", flush=True)
                continue
            es_edificio = indice < len(edificios)
            if es_edificio.sum() < PUNTOS_MINIMOS:
                continue
            normal = normalizar_parches(parches, parches[es_edificio])
            nuevo = ~visto[indice]
            visto[indice] = True
            partes.append((indice[nuevo], normal[nuevo].astype(np.float16), pasada.fecha))
            if nuevo.mean() < 0.15 or pasada.nubes < 3:
                break
        return cuadro, partes

    indices, parches, cuadros, fechas = [], [], [], []
    inicio = time.time()
    with ThreadPoolExecutor(3) as hilos:
        tareas = [hilos.submit(leer_cuadro, c) for c in por_cuadro]
        for hecho, tarea in enumerate(as_completed(tareas), 1):
            cuadro, partes = tarea.result()
            for indice, normal, fecha in partes:
                indices.append(indice)
                parches.append(normal)
                cuadros += [cuadro] * len(indice)
                fechas += [fecha] * len(indice)
            if hecho % 10 == 0:
                print(f"  {hecho} de {len(tareas)} cuadros, {time.time() - inicio:.0f} s", flush=True)
    return np.concatenate(indices), np.concatenate(parches), np.array(cuadros), np.array(fechas)


def ajustar(x, parches, y, entrena, control) -> tuple[dict, RedEntrenada]:
    azar = np.random.default_rng(SEMILLA)
    tablas = {n: m.fit(x[entrena], y[entrena]) for n, m in modelos_de_tabla().items()}
    muestra = azar.choice(entrena, min(len(entrena), MAX_MUESTRAS_RED), replace=False)
    red = RedEntrenada(Memoria(parches), epocas=8).fit(muestra, y[muestra], control, y[control])
    return tablas, red


def entrenar_modelos(parches: np.ndarray, y: np.ndarray, grupo: np.ndarray) -> tuple[Conjunto, dict, np.ndarray]:
    """Mide con cuadros que los modelos nunca vieron y después entrena con todo."""
    x = rasgos_parche(parches.astype(np.float32))
    puntajes: dict[str, np.ndarray] = {}
    for vuelta, (resto, prueba) in enumerate(GroupKFold(min(PLIEGUES, len(set(grupo)))).split(x, y, grupo)):
        inicio = time.time()
        azar = np.random.default_rng(SEMILLA + vuelta)
        unicos = np.unique(grupo[resto])
        es_control = np.isin(grupo[resto], azar.choice(unicos, max(1, len(unicos) // 8), replace=False))
        tablas, red = ajustar(x, parches, y, resto[~es_control], resto[es_control])
        for nombre, modelo in tablas.items():
            puntajes.setdefault(nombre, np.zeros(len(y)))[prueba] = modelo.predict_proba(x[prueba])[:, 1]
        puntajes.setdefault("Red convolucional", np.zeros(len(y)))[prueba] = red.predict(prueba)
        print(f"Pliegue {vuelta + 1}: {len(resto)} muestras, {time.time() - inicio:.0f} s", flush=True)
    vacios = {n: np.sort(p[y == 0]) for n, p in puntajes.items()}
    medio = np.mean([rango(vacios[n], p) for n, p in puntajes.items()], axis=0)
    junto = np.sort(medio[y == 0])

    def medir(p: np.ndarray) -> dict:
        corte = np.quantile(p[y == 0], 1 - FALSOS_ALTA)
        return {"auc": round(float(roc_auc_score(y, p)), 3), "encuentra": round(float((p[y == 1] > corte).mean()), 3)}

    medidas = {n: medir(p) for n, p in puntajes.items()}
    medidas["Combinación"] = medir(medio)
    azar = np.random.default_rng(SEMILLA)
    unicos = np.unique(grupo)
    es_control = np.isin(grupo, azar.choice(unicos, max(1, len(unicos) // 8), replace=False))
    tablas, red = ajustar(x, parches, y, np.flatnonzero(~es_control), np.flatnonzero(es_control))
    return Conjunto(tablas, red, vacios, junto), medidas, 1 - rango(junto, medio)


def anotar(tabla: pd.DataFrame, indice: np.ndarray, falsos: np.ndarray, fecha: str) -> None:
    """Suma una revisión a la historia de cada edificio."""
    antes = tabla.loc[indice, "falsos"].to_numpy()
    mezcla = np.where(np.isnan(antes), falsos, (1 - PESO_NUEVO) * antes + PESO_NUEVO * falsos)
    tabla.loc[indice, "falsos"] = np.round(mezcla, 3)
    # Al repasar se leen pasadas viejas, que no deben tapar una fecha más nueva.
    visto = indice[falsos <= FALSOS_ALTA]
    for columna, cuales in (("revisado", indice), ("visto", visto)):
        tabla.loc[cuales, columna] = [max(f, fecha) if isinstance(f, str) else fecha for f in tabla.loc[cuales, columna]]


def leer_tabla() -> pd.DataFrame:
    return pd.read_csv(TABLA, dtype={"revisado": object, "visto": object, "departamento": str})


def validar(tabla: pd.DataFrame, antes: int | None = None) -> None:
    """Impide publicar datos rotos."""
    assert tabla.id.is_unique
    assert not candidatos.protegido(tabla.lon.to_numpy(), tabla.lat.to_numpy()).any(), "Hay puntos en un territorio protegido"
    assert tabla.departamento.nunique() >= 30
    if antes is not None:
        assert len(tabla) == antes


def guardar(tabla: pd.DataFrame, resumen: dict, hoy: datetime) -> None:
    niveles = tabla.falsos.map(nivel)
    reciente = (hoy - timedelta(days=30)).strftime("%Y-%m-%d")
    for nombre, grupo in tabla.groupby("departamento"):
        resumen["departamentos"].setdefault(nombre, {}).update(
            marcados=len(grupo),
            en_selva=int((grupo.selva >= candidatos.SELVA).sum()),
            senal_alta=int((niveles[grupo.index] == "alta").sum()),
            revisados_30_dias=int((grupo.revisado.fillna("") >= reciente).sum()),
        )
    resumen["marcados"] = len(tabla)
    resumen["senal"] = {n: int((niveles == n).sum()) for n in ("alta", "media", "baja", "sin revisar")}
    resumen["actualizado"] = hoy.strftime("%Y-%m-%dT%H:%M:%SZ")
    DATOS.mkdir(exist_ok=True)
    tabla.to_csv(TABLA, index=False)
    RESUMEN.write_text(json.dumps(resumen, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(resumen, ensure_ascii=False, indent=2), flush=True)


def entrenar(hoy: datetime) -> None:
    azar = np.random.default_rng(SEMILLA)
    print("Edificios:", flush=True)
    todos = candidatos.reunir_edificios()
    puntos = candidatos.a_esfera(todos.lon.to_numpy(), todos.lat.to_numpy())
    arbol = cKDTree(puntos)
    deptos = candidatos.Departamentos()
    solos = candidatos.aislados(todos, arbol, puntos, deptos)
    print(f"{len(todos)} edificios, {len(solos)} solos en Colombia", flush=True)
    solos["selva"] = candidatos.parte_de_selva(solos.lon.to_numpy(), solos.lat.to_numpy())
    tabla = candidatos.repartir(solos)
    vacios = candidatos.terrenos_vacios(tabla, arbol, azar)
    vacios = vacios.sample(min(len(vacios), VACIOS_POR_EDIFICIO * len(tabla)), random_state=SEMILLA)
    totales = solos.departamento.value_counts()
    del todos, puntos, arbol, solos

    pasadas = buscar_pasadas(datetime(hoy.year, 1, 1, tzinfo=timezone.utc), hoy)
    print(f"{len(tabla)} edificios elegidos, {len(pasadas)} pasadas de {hoy.year}", flush=True)
    indice, parches, cuadros, fechas = reunir_muestras(tabla, vacios, pasadas)
    y = (indice < len(tabla)).astype(int)
    print(f"{int(y.sum())} vistas de edificios y {int((y == 0).sum())} de terrenos vacíos", flush=True)
    conjunto, medidas, falsos = entrenar_modelos(parches, y, cuadros)
    conjunto.guardar()

    tabla = pd.DataFrame(
        {
            "id": np.arange(1, len(tabla) + 1),
            "lon": tabla.lon.round(5),
            "lat": tabla.lat.round(5),
            "departamento": tabla.departamento,
            "area": tabla.area.round().astype(int),
            "vecino": tabla.vecino.round().astype(int),
            "selva": tabla.selva.astype(float).round(2),
            "falsos": np.nan,
            "revisado": pd.Series([None] * len(tabla), dtype=object),
            "visto": pd.Series([None] * len(tabla), dtype=object),
            "muestra": 1,
            "fuente": tabla.fuente,
        }
    )
    for fecha in np.unique(fechas):
        aqui = (fechas == fecha) & (y == 1)
        unicos, primero = np.unique(indice[aqui], return_index=True)
        anotar(tabla, unicos, falsos[aqui][primero], str(fecha))
    validar(tabla)
    resumen = {
        "aislamiento_m": candidatos.AISLAMIENTO_M,
        "entrenado": hoy.strftime("%Y-%m-%d"),
        "modelos": medidas,
        "departamentos": {n: {"solos": int(totales.get(n, 0))} for n in sorted(deptos.nombres)},
    }
    guardar(tabla, resumen, hoy)
    # El proceso diario empieza con lo publicado después de hoy.
    recientes = {p.id: p.fecha for p in pasadas if p.fecha >= (hoy - timedelta(days=DIAS_BUSQUEDA * 2)).strftime("%Y-%m-%d")}
    REVISADAS.write_text(json.dumps(recientes, indent=0, sort_keys=True) + "\n")


def diario(hoy: datetime) -> None:
    inicio = time.time()
    resumen = json.loads(RESUMEN.read_text())
    dia = hoy.astimezone(BOGOTA).strftime("%Y-%m-%d")
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and resumen.get("ultima_revision", {}).get("dia") == dia:
        print("Hoy ya se hizo la revisión.")
        return
    tabla = leer_tabla()
    antes = len(tabla)
    revisadas = json.loads(REVISADAS.read_text())
    conjunto = Conjunto.cargar()
    nuevas = [p for p in buscar_pasadas(hoy - timedelta(days=DIAS_BUSQUEDA), hoy) if p.id not in revisadas]
    print(f"{len(nuevas)} pasadas nuevas", flush=True)
    lon, lat = tabla.lon.to_numpy(), tabla.lat.to_numpy()
    tocados: set[int] = set()
    turno = threading.Lock()
    # De la más vieja a la más nueva, para que quede la fecha más reciente.
    for pasada in sorted(nuevas, key=lambda p: p.fecha):
        if time.time() - inicio > MINUTOS_DIARIOS * 60:
            print("Se acabó el tiempo de hoy. Las demás quedan para mañana.", flush=True)
            break
        try:
            indice, parches = leer_parches(pasada, lon, lat)
        except Exception as error:  # Se vuelve a intentar mañana.
            print(f"  {pasada.id}: {error}", flush=True)
            continue
        revisadas[pasada.id] = pasada.fecha
        if len(indice) < PUNTOS_MINIMOS:
            continue
        anotar(tabla, indice, evaluar(conjunto, parches, np.arange(len(indice)), turno), pasada.fecha)
        tocados.update(indice.tolist())
        print(f"  {pasada.id}: {len(indice)} edificios, {time.time() - inicio:.0f} s", flush=True)
    validar(tabla, antes)
    resumen["ultima_revision"] = {"dia": dia, "pasadas": len(nuevas), "edificios": len(tocados)}
    guardar(tabla, resumen, hoy)
    limite = (hoy - timedelta(days=DIAS_BUSQUEDA * 2)).strftime("%Y-%m-%d")
    vigentes = {i: f for i, f in revisadas.items() if f >= limite}
    REVISADAS.write_text(json.dumps(vigentes, indent=0, sort_keys=True) + "\n")


def completar(hoy: datetime, todo: bool = False) -> None:
    """Recorre más pasadas del año donde quedan edificios sin ver, o para verlos todos otra vez."""
    tabla, resumen = leer_tabla(), json.loads(RESUMEN.read_text())
    antes = len(tabla)
    conjunto = Conjunto.cargar()
    lon, lat = tabla.lon.to_numpy(), tabla.lat.to_numpy()
    falta = np.ones(len(tabla), bool) if todo else tabla.falsos.isna().to_numpy(copy=True)
    # Volver a mirar la misma imagen no dice nada nuevo.
    usadas = tabla.revisado.where(tabla.falsos.notna()).fillna("").to_numpy(copy=True)
    print(f"{falta.sum()} edificios por ver", flush=True)
    por_cuadro: dict[str, list[Pasada]] = {}
    for pasada in sorted(buscar_pasadas(datetime(hoy.year, 1, 1, tzinfo=timezone.utc), hoy), key=lambda p: p.nubes):
        por_cuadro.setdefault(pasada.cuadro, []).append(pasada)

    inicio, turno = time.time(), threading.Lock()

    def leer_cuadro(pasadas: list[Pasada]):
        partes, quedan = [], falta.copy()
        for pasada in pasadas[:PASADAS_PARA_COMPLETAR]:
            if time.time() - inicio > MINUTOS_PARA_COMPLETAR * 60:
                break
            try:
                dentro = ubicar(pasada, lon, lat)[0]
                if quedan[dentro].sum() <= CASI_TODO * len(dentro):
                    break
                indice, parches = leer_parches(pasada, lon, lat)
            except Exception as error:
                print(f"  {pasada.id}: {error}", flush=True)
                continue
            nuevo = np.flatnonzero(quedan[indice] & (usadas[indice] != pasada.fecha))
            if len(nuevo):
                partes.append((indice[nuevo], evaluar(conjunto, parches, nuevo, turno), pasada.fecha))
                quedan[indice[nuevo]] = False
        return partes

    with ThreadPoolExecutor(3) as hilos:
        tareas = [hilos.submit(leer_cuadro, p) for p in por_cuadro.values()]
        for hecho, tarea in enumerate(as_completed(tareas), 1):
            for indice, falsos, fecha in tarea.result():
                sirve = falta[indice]
                if sirve.any():
                    anotar(tabla, indice[sirve], falsos[sirve], fecha)
                    falta[indice] = False
            if hecho % 20 == 0:
                print(f"  {hecho} de {len(tareas)} cuadros, faltan {falta.sum()}, {time.time() - inicio:.0f} s", flush=True)
    print(f"{falta.sum()} siguen sin ver", flush=True)
    validar(tabla, antes)
    guardar(tabla, resumen, hoy)


def unir(antes: pd.DataFrame, solos: pd.DataFrame) -> pd.DataFrame:
    """Suma los edificios nuevos sin perder la historia de los que ya estaban."""
    nuevos = pd.DataFrame(
        {
            "lon": solos.lon.round(5),
            "lat": solos.lat.round(5),
            "departamento": solos.departamento,
            "area": solos.area.round().astype(int),
            "vecino": solos.vecino.round().astype(int),
            "selva": solos.selva.astype(float).round(2),
            "fuente": solos.fuente,
        }
    ).drop_duplicates(["lon", "lat"])
    historia = antes[["lon", "lat", "falsos", "revisado", "visto", "muestra"]]
    todos = nuevos.merge(historia, on=["lon", "lat"], how="left")
    # Los departamentos con pocos edificios se ven completos también de lejos.
    pequeno = todos.groupby("departamento").lon.transform("size") <= candidatos.POR_DEPARTAMENTO
    todos["muestra"] = todos.muestra.fillna(0).astype(int).where(~pequeno, 1)
    todos = todos.sort_values(["departamento", "lon", "lat"]).reset_index(drop=True)
    todos.insert(0, "id", np.arange(1, len(todos) + 1))
    todos["fuente"] = todos.pop("fuente")
    return todos


def guardar_grupos(grupos: pd.DataFrame, hoy: datetime) -> None:
    """Un archivo por cada cuadro de medio grado, para que el servidor lea solo lo que le piden."""
    vistos = pd.read_csv(candidatos.VISTOS)
    grupos = pd.concat([grupos.assign(foto=None), vistos[vistos.edificios > 1].assign(area=0)], ignore_index=True)
    assert not candidatos.protegido(grupos.lon.to_numpy(), grupos.lat.to_numpy()).any(), "Hay grupos en un territorio protegido"
    shutil.rmtree(GRUPOS, ignore_errors=True)
    GRUPOS.mkdir(parents=True)
    nombres = sorted(grupos.departamento.unique())
    # Se redondea antes de repartir, para que cada punto quede en el archivo de su cuadro.
    tabla = pd.DataFrame(
        {
            "lon": grupos.lon.round(5),
            "lat": grupos.lat.round(5),
            "departamento": grupos.departamento.map(nombres.index),
            "edificios": grupos.edificios.astype(int),
            "area": grupos.area.round().astype(int),
            "foto": grupos.foto,
        }
    ).sort_values(["lon", "lat"])
    x, y = (np.floor(tabla[c] / GRADOS_POR_ARCHIVO).astype(int) for c in ("lon", "lat"))
    zonas = []
    for (i, j), zona in tabla.groupby([x.to_numpy(), y.to_numpy()]):
        zonas.append(f"{i}/{j}")
        # Los vistos en una foto llevan su fecha en vez del área.
        filas = [[*f[:4], None, f[5]] if isinstance(f[5], str) else list(f[:5]) for f in zona.itertuples(index=False, name=None)]
        (GRUPOS / f"{i}_{j}.json").write_text(json.dumps({"rows": filas}, separators=(",", ":")) + "\n")
    indice = {"total": len(tabla), "actualizado": hoy.strftime("%Y-%m-%dT%H:%M:%SZ"), "departamentos": nombres, "zonas": zonas}
    (GRUPOS / "indice.json").write_text(json.dumps(indice, ensure_ascii=False, indent=2) + "\n")
    print(f"{len(tabla)} grupos pequeños: {grupos.edificios.value_counts().sort_index().to_dict()}", flush=True)


def ampliar(hoy: datetime) -> None:
    todos = candidatos.reunir_edificios()
    puntos = candidatos.a_esfera(todos.lon.to_numpy(), todos.lat.to_numpy())
    arbol, deptos = cKDTree(puntos), candidatos.Departamentos()
    guardar_grupos(candidatos.grupos(todos, arbol, puntos, deptos), hoy)
    solos = candidatos.aislados(todos, arbol, puntos, deptos)
    del todos, puntos, arbol
    solos["selva"] = candidatos.parte_de_selva(solos.lon.to_numpy(), solos.lat.to_numpy())
    antes = leer_tabla()
    tabla = unir(antes, solos)
    print(f"{len(antes)} edificios antes, {len(tabla)} ahora, {tabla.falsos.notna().sum()} con historia", flush=True)
    # Un edificio deja de estar solo si aparece otro cerca. Los que siguen conservan su historia.
    siguen = antes.merge(tabla[["lon", "lat"]], on=["lon", "lat"])
    print(f"{len(antes) - len(siguen)} ya no están solos", flush=True)
    assert len(siguen) >= 0.6 * len(antes)
    assert tabla.falsos.notna().sum() == siguen.falsos.notna().sum()
    validar(tabla)
    guardar(tabla, json.loads(RESUMEN.read_text()), hoy)
    completar(hoy)


def mirar(hoy: datetime) -> None:
    """Explica por qué un lugar no está marcado."""
    fuentes = {"Google": candidatos.descargar_edificios(), "Microsoft": microsoft.descargar(candidatos.CAJA)}
    arboles = {n: cKDTree(candidatos.a_esfera(t.lon.to_numpy(), t.lat.to_numpy())) for n, t in fuentes.items()}
    for lugar in os.environ.get("LUGARES", "").split():
        centro = candidatos.a_esfera(*(np.array([float(v)]) for v in lugar.split(",")))[0]
        for nombre, arbol in arboles.items():
            metros, cerca = arbol.query(centro, k=12, distance_upper_bound=200)
            hay = [(m, fuentes[nombre].iloc[i]) for m, i in zip(metros, cerca) if np.isfinite(m)]
            texto = ", ".join(f"{m:.0f} m ({f.area:.0f} m², {f.conf:.2f})" for m, f in hay)
            print(f"{lugar} {nombre}: {texto or 'nada a menos de 200 m'}", flush=True)
    otra = fuentes["Microsoft"]
    print("Confianza de Microsoft:", otra.conf.describe().round(2).to_dict(), "sin dato", round(float((otra.conf < 0).mean()), 3))
    deptos = candidatos.Departamentos()
    dentro = deptos.de(otra.lon.to_numpy(), otra.lat.to_numpy())
    metros = arboles["Google"].query(arboles["Microsoft"].data, workers=-1)[0]
    for limite in (15, 25, 50, 200, 1000):
        print(f"Microsoft en Colombia: {(dentro > 0).sum()} edificios, {((dentro > 0) & (metros > limite)).sum()} a más de {limite} m de uno de Google")


PROGRAMAS = {
    "entrenar": entrenar,
    "ampliar": ampliar,
    "completar": completar,
    "repasar": lambda hoy: completar(hoy, todo=True),
    "diario": diario,
    "mirar": mirar,
}

if __name__ == "__main__":
    PROGRAMAS[sys.argv[1]](datetime.now(timezone.utc))
