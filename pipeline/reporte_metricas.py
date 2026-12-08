"""Lectura automática del reporte: artefactos de drift, alertas, tendencias y comparaciones.

Son funciones puras sobre las tablas que recibe el reporte (sin HTML ni gráficos), para poder
testearlas y explicarlas solas. `reporte.py` solo las dibuja.

Los umbrales están acá arriba, cada uno con su porqué. El reporte INFORMA, no decide: la
campeona se cambia en produccion.yaml, y las estrategias se definen con 2019 (HANDOFF §3).
"""
import re

import numpy as np
import pandas as pd

from comun import config
from comun.meses import PRIMER_MES_PROHIBIDO, sumar_meses
from pipeline.config_produccion import Tiempo
from pipeline.drift import SUAVIZADO

# El PSI más alto posible con el suavizado de drift.py: toda la masa pasa de un bin a otro que
# estaba vacío (p. ej. una variable que llega entera en cero y `reparar` deja en nulo).
# 2·(1−ε)·ln(1/ε) ≈ 18,42. No mide drift: avisa que la variable se rompió.
TOPE_PSI = 2 * (1 - SUAVIZADO) * np.log(1 / SUAVIZADO)

PSI_ALTO = 0.25              # regla habitual del PSI: > 0,25 es un cambio fuerte
FRACCION_RECURRENTE = 0.5    # alto en ≥ la mitad de los meses anteriores: es de la variable, no del mes
AVALANCHA_REPARACIONES = 10  # ~7 % de las 152 variables: ya no es un detalle de formato del archivo
MIN_ARTEFACTOS = 10          # idem, contado en variables cuyo PSI es artefacto de la reparación
SALTO_SCORE = 1.5            # p50 del score 50 % arriba (o abajo) de la mediana de los meses anteriores
PERDIDA_CORTE = 0.10         # el corte fijo deja afuera más del 10 % de la ganancia óptima del mes
JACCARD_REDUNDANTE = 0.9     # comparten ≥ 90 % de los enviados: la segunda estrategia casi no aporta
CAIDA_JACCARD = 0.03         # el solapamiento cae 3 puntos de un mes a otro: algo movió el ranking
MIN_MESES_RECOMENDAR = 3     # con menos meses con clase, cualquier diferencia es ruido
BOOTSTRAP_B = 1000           # remuestreos para el intervalo de la diferencia entre estrategias
BOOTSTRAP_CONFIANZA = 0.95   # nivel del intervalo: para sugerir un cambio, entero arriba de 0
SALTO_NULOS = 0.20           # los nulos de una variable suben 20 puntos de un mes a otro
CAIDA_AUC = 0.02             # el AUC cae más que lo que se mueve de un mes a otro (~0,01): mirar el modelo
DESVIO_BAJAS = 0.50          # bajas esperadas 50 % lejos de las reales (en 201911 y 201912, hasta 16 %)
NO_CRECE = 1e-3              # s/mes: por debajo, un paso no crece (es ruido numérico del ajuste)

# Detección que solo avisa. Calibrada con los cambios mes a mes de 2019, sin mirar 2020: sin contar las
# variables que ese año llegaron rotas, los ceros subieron como mucho 22 puntos y la mediana o el p99
# cambiaron hasta 3,4 veces en casi todas.
SALTO_CEROS = 0.30           # la proporción de ceros sube 30 puntos de un mes a otro
CAMBIO_ESCALA = 5.0          # la mediana o el p99 cambian 5 veces o más
CAMBIO_CLIENTES = 0.05       # filas, altas o bajas de clientes: más del 5 % del mes anterior
CONTAGIO_ALTO = 0.01         # los lags y deltas que miran un mes roto pesan ≥ 1 % en el modelo
IMPORTANCIA_MINIMA = 0.005   # una variable que pesa < 0,5 % del modelo no dispara una alerta por su drift
FAMILIA_ROTA = 3             # 3 o más columnas rotas de una familia: las otras que cambian pueden estar rotas a medias
# Columnas que salen del mismo origen (se busca en orden: gana la primera que coincide)
FAMILIAS = [
    ("transacciones y canales", re.compile(
        r"trx|_quarter|transacciones|cajas_|cajeros|atm|autoservicio|cheques|callcenter|homebanking|mobile_app|"
        r"internet|^[cm]t?tarjeta_\w+_(?:consumo|descuentos)")),
    ("rentabilidad y comisiones", re.compile(r"rentabilidad|comisiones|_margen")),
    ("resumen de tarjetas", re.compile(r"^(?:Visa|Master)_")),
    ("préstamos", re.compile(r"prestamos")),
    ("cuentas, inversiones y saldos", re.compile(r"cuenta|caja_ahorro|plazo_fijo|inversion")),
]
# Fechas de las tarjetas: cambian con el calendario, no con los clientes. No se les calcula drift ni escala.
VARIABLES_FECHA = re.compile(r"_(fultimo_cierre|Fvencimiento|Finiciomora)$")

COLUMNAS_ALERTAS = ["foto_mes", "nivel", "tipo", "etiqueta", "mensaje", "accion"]
# Qué hacer ante cada alerta (lo mismo, con más detalle, en docs/OPERACION.md §3)
ACCIONES = {
    "tiempo": "Mirar el paso más lento en Tiempos. La salida del mes es válida: no hay que reprocesar.",
    "calidad_datos": "Pedir el archivo corregido y reprocesar el mes. Si no hay, la salida sirve, con cautela.",
    "reparaciones": "Ver qué variables son en Calidad de datos. Si el origen manda una corrección, reprocesar.",
    "score": "Revisar primero Calidad de datos; si está bien, mirar Drift en el anexo.",
    "reentreno": "Discutir con el equipo si se entrena un modelo nuevo. Este mes sale igual con el actual.",
    "contagio": "Tenerlo en cuenta al leer los scores. Se arregla reprocesando el mes roto y los siguientes.",
    "rotura_parcial": "Preguntar por esas variables junto con el archivo corregido: puede ser el mismo problema.",
    "drift": "Nada urgente: ver si se repite el mes que viene o si baja el AUC. Ahí, evaluar reentrenar.",
    "corte": "Anotarlo para revisar la regla de corte con el equipo. Este mes ya no se puede cambiar.",
}
NIVELES = {"rojo": 2, "amarillo": 1, "verde": 0}


def _millones(x: float) -> str:
    """254650000 → '254,65M' (coma decimal, como en el resto de los documentos del equipo)."""
    return f"{x / 1e6:,.2f}M".replace(",", "X").replace(".", ",").replace("X", ".")


def _millones_signo(x: float) -> str:
    """-3300000 → '−3,30M'; 3300000 → '+3,30M'."""
    return ("+" if x > 0 else "−" if x < 0 else "") + _millones(abs(x))


def _entero(x) -> str:
    """4500 → '4.500'."""
    return f"{round(x):,}".replace(",", ".").replace("-", "−")


def _porcentaje(x: float, decimales: int = 1) -> str:
    """0.0543 → '5,4%'."""
    return f"{x:.{decimales}%}".replace(".", ",")


def _decimal(x: float, decimales: int = 2) -> str:
    """0.947 → '0,95'."""
    return f"{x:.{decimales}f}".replace(".", ",")


def _signo(x: float) -> str:
    """0.012 → '+1,2%'; -0.012 → '−1,2%'."""
    return f"{x:+.1%}".replace(".", ",").replace("-", "−")


def corte_legible(corte: str) -> str:
    """'top_n 4500' → 'los 4.500 de mayor probabilidad'; 'proporcion 3.5%' → 'el 3,5% de mayor probabilidad'."""
    tipo, _, valor = str(corte).partition(" ")
    if tipo == "top_n" and valor.isdigit():
        return f"los {_entero(int(valor))} de mayor probabilidad"
    if tipo == "proporcion":
        return f"el {valor.replace('.', ',')} de mayor probabilidad"
    return str(corte)


def _mmss(segundos: float) -> str:
    """193 → '3:13'."""
    return f"{int(segundos // 60)}:{int(segundos % 60):02d}"


# --- Drift: separar el dato roto del drift real --------------------------------

def marcar_artefactos(drift: pd.DataFrame, reparaciones: pd.DataFrame) -> pd.DataFrame:
    """Agrega `artefacto` (el PSI viene de una reparación, no de un cambio de la población).

    Regla, verificada con 202001–202006: el drift se calcula sobre el mes REPARADO, así que una
    columna que `reparar` dejó en nulo da un PSI enorme. Lo es si la variable se reparó en el
    mes o, para la comparación contra el mes anterior, en ese mes anterior (202003 contra un
    202002 roto también da PSI alto). El valor solo no alcanza: según los nulos que tenía la
    referencia, un artefacto da 18,42 pero también 17,9 o 13,6.
    `capeado` (PSI en el tope teórico) queda como dato informativo.
    """
    d = drift.copy()
    d["contra"] = d["contra"].astype(str)
    reparadas = set(zip(reparaciones["foto_mes"].astype(int), reparaciones["columna"]))
    # dtype=bool explícito: con una tabla vacía, una lista vacía quedaría como object y
    # d[d["artefacto"]] se leería como selección de columnas
    d["artefacto"] = np.array([
        (int(m), v) in reparadas or (c == "mes_anterior" and (sumar_meses(int(m), -1), v) in reparadas)
        for m, v, c in zip(d["foto_mes"], d["variable"], d["contra"])], dtype=bool)
    d["capeado"] = d["psi"] >= 0.99 * TOPE_PSI
    return d


def familia(variable: str) -> str:
    return next((nombre for nombre, patron in FAMILIAS if patron.search(variable)), "otras")


def preparar_drift(drift: pd.DataFrame, ajuste: pd.DataFrame, importancia: pd.DataFrame,
                   campeona: str) -> pd.DataFrame:
    """La tabla de drift que lee el reporte: contra los meses de ajuste y contra el mes anterior.

    `drift` es la del pipeline, que compara con 201912 y con el mes anterior. Un solo mes es una mala
    referencia: si hay tabla contra los meses de ajuste, reemplaza a la de 201912. Las variables de fecha
    se sacan. prioridad = PSI × peso de la variable en la campeona.
    """
    d = drift
    if len(ajuste):
        d = pd.concat([drift[drift["contra"].astype(str) == "mes_anterior"], ajuste], ignore_index=True)
    d = d[[not VARIABLES_FECHA.search(str(v)) for v in d["variable"]]].reset_index(drop=True)
    peso = importancia[importancia["estrategia"] == campeona].set_index("variable")["importancia"]
    # sin importancias a mano queda vacía (NaN): no se filtra nada por peso
    d["importancia"] = d["variable"].map(peso).fillna(0.0).astype(float) if len(peso) else np.nan
    d["prioridad"] = d["psi"] * d["importancia"]
    return d


def marcar_parciales(drift: pd.DataFrame, reparaciones: pd.DataFrame) -> pd.DataFrame:
    """Agrega `rotura_parcial`: cambió fuerte contra el mes anterior, no se reparó, y ese mes se rompió su familia.

    Ejemplo: ctrx_quarter en 202006, cuando llegaron en cero decenas de variables de transacciones. Es más
    probable que esté mal calculada en origen que un cambio real de los clientes.
    """
    d = drift.copy()
    rotas = {(int(m), familia(c)): 0 for m, c in zip(reparaciones["foto_mes"], reparaciones["columna"])}
    for m, c in zip(reparaciones["foto_mes"], reparaciones["columna"]):
        rotas[(int(m), familia(c))] += 1
    saltaron = {(int(m), v) for a, p, m, v, contra in zip(d["artefacto"], d["psi"], d["foto_mes"], d["variable"], d["contra"])
                if not a and p > PSI_ALTO and contra == "mes_anterior" and familia(v) != "otras"
                and rotas.get((int(m), familia(v)), 0) >= FAMILIA_ROTA}
    d["rotura_parcial"] = np.array([(int(m), v) in saltaron for m, v in zip(d["foto_mes"], d["variable"])], dtype=bool)
    return d


def marcar_recurrentes(drift: pd.DataFrame) -> pd.DataFrame:
    """Agrega `recurrente`: la variable ya tenía PSI real alto en ≥ la mitad de los meses previos.

    Ejemplo: Visa_fultimo_cierre da ~6,8 casi todos los meses (cambia con la fecha de cierre).
    Es un rasgo de la variable: se muestra, pero no se alerta cada mes como algo nuevo.
    """
    d = drift.copy()
    d["recurrente"] = False
    real = d[~d["artefacto"]]
    if real.empty:
        return d
    alto = (real.groupby(["foto_mes", "variable"])["psi"].max() > PSI_ALTO).unstack(fill_value=False)
    meses = sorted(alto.index)
    recurrentes = set()
    for i, mes in enumerate(meses[1:], start=1):
        fraccion = alto.loc[meses[:i]].astype(float).mean()
        recurrentes |= {(mes, v) for v in fraccion[fraccion >= FRACCION_RECURRENTE].index}
    d["recurrente"] = np.array([(int(m), v) in recurrentes for m, v in zip(d["foto_mes"], d["variable"])],
                               dtype=bool)
    return d


# --- Datos ---------------------------------------------------------------------

# Qué significa cada anomalía y cada tratamiento de reparar.py, en palabras. Si se suma una regla
# allá, el test test_toda_anomalia_tiene_su_explicacion obliga a explicarla acá.
QUE_LLEGO = {
    "faltante": "la columna no vino en el archivo",
    "toda_cero": "vino toda en cero (el mes anterior tenía valores)",
    "toda_nula": "vino toda vacía (el mes anterior tenía valores)",
    "tipo_no_convertible": "trae valores que no son del tipo esperado",
    "extra": "columna que no existe en la historia",
}
QUE_SE_HIZO = {
    "a_nulo": ("se dejó en nulo", "un cero o un texto falso es un dato inventado; qué pasa después con ese nulo "
                                  "depende de cada estrategia"),
    "descartar": ("se descartó", "los modelos no la conocen: no se entrenaron con ella"),
}


def tratamientos(reparaciones: pd.DataFrame) -> pd.DataFrame:
    """Qué llegó → qué se hizo → por qué, con cuántas variables, por mes."""
    columnas = ["foto_mes", "variables", "que_llego", "que_se_hizo", "por_que"]
    if reparaciones.empty:
        return pd.DataFrame(columns=columnas)
    g = reparaciones.groupby(["foto_mes", "tipo", "regla"]).size().rename("variables").reset_index()
    g["que_llego"] = g["tipo"].map(QUE_LLEGO).fillna(g["tipo"])
    g["que_se_hizo"] = [QUE_SE_HIZO.get(r, (r, ""))[0] for r in g["regla"]]
    g["por_que"] = [QUE_SE_HIZO.get(r, (r, ""))[1] for r in g["regla"]]
    return g[columnas]


# Qué termina recibiendo el modelo de cada estrategia (los códigos los arma reporte_datos.tratamiento)
TRATAMIENTOS = {
    "estimada": "la completa con un valor estimado a partir de las otras variables (Bayesian Ridge) y marca que faltaba",
    "relleno_fijo": "la completa con un valor fijo y marca que faltaba",
    "nulo": "la deja en nulo, y los modelos aprendieron qué hacer con ese nulo",
    "nulo_como_cero": "la deja en nulo, pero los modelos leen ese nulo como 0",
    "nulo_mixto": "la deja en nulo: una parte de los modelos lo lee como 0 y otra aprendió qué hacer",
    "sin_uso": "la deja en nulo; los modelos no usan esa columna del mes",
    "descartada": "la descarta: no es una columna conocida",
}


def resumen_tratamiento(tratamiento: pd.DataFrame, psi_score: pd.DataFrame) -> pd.DataFrame:
    """Por mes roto y estrategia: con cuántas variables hizo cada cosa y cuánto se movió su score ese mes."""
    filas = []
    for (mes, estrategia), g in tratamiento.groupby(["foto_mes", "estrategia"]):
        cuenta = g["tratamiento"].value_counts()
        que = [f"{cuenta[t]} variable{'s' if cuenta[t] > 1 else ''}: {texto}"
               for t, texto in TRATAMIENTOS.items() if t in cuenta]
        filas.append((int(mes), estrategia, len(g), que))
    t = pd.DataFrame(filas, columns=["foto_mes", "estrategia", "variables", "que_hizo"])
    psi = {(int(f.foto_mes), f.estrategia): f.psi_mes_anterior for f in psi_score.itertuples(index=False)}
    t["psi_mes_anterior"] = [psi.get(k, np.nan) for k in zip(t["foto_mes"], t["estrategia"])]
    return t


TIPOS_ROTURA = QUE_LLEGO | {
    "constante": "quedó con un solo valor (antes variaba)",
    "salto_ceros": "los ceros subieron de golpe, sin llegar a toda la columna",
    "salto_nulos": "los nulos subieron de golpe, sin llegar a toda la columna",
    "sigue_nula": "sigue toda vacía desde el mes anterior",
    "cambio_escala": "sus valores cambiaron de escala",
}


def roturas(reparaciones: pd.DataFrame, drift_marcado: pd.DataFrame, saltos: pd.DataFrame) -> pd.DataFrame:
    """El registro único de lo que llegó raro, se haya tratado o no. Es común a todas las estrategias."""
    columnas = ["foto_mes", "columna", "tipo_rotura", "metrica", "valor", "umbral", "tratada"]
    r = reparaciones[["foto_mes", "columna", "tipo"]].rename(columns={"tipo": "tipo_rotura"})
    r = r.assign(metrica="columna entera", valor=1.0, umbral=1.0, tratada=True)
    s = sospechosas(drift_marcado, reparaciones)
    antes, ahora = s["nulos_antes"].astype(float), s["nulos_ahora"].astype(float)
    sigue = antes >= 1
    n = pd.DataFrame({"foto_mes": s["foto_mes"], "columna": s["variable"],
                      "tipo_rotura": np.where(sigue, "sigue_nula", "salto_nulos"),
                      "metrica": np.where(sigue, "proporción de nulos", "suba de nulos"),
                      "valor": np.where(sigue, ahora, ahora - antes),
                      "umbral": np.where(sigue, 1.0, SALTO_NULOS), "tratada": False})
    partes = [p for p in (r, n, saltos.assign(tratada=False)) if len(p)]
    if not partes:
        return pd.DataFrame(columns=columnas).astype({"tratada": bool})
    return pd.concat(partes, ignore_index=True)[columnas].sort_values(["foto_mes", "tipo_rotura", "columna"],
                                                                      ignore_index=True)


def salud_archivo(archivo: pd.DataFrame, roturas_: pd.DataFrame) -> pd.DataFrame:
    """Los chequeos de cada archivo en formato semáforo: foto_mes, chequeo, valor, umbral, nivel."""
    filas = []
    for a in archivo.sort_values("foto_mes").itertuples(index=False):
        cambio = a.filas / a.filas_mes_anterior - 1
        for chequeo, valor, texto in (
                ("Clientes contra el mes anterior", abs(cambio), f"{_entero(a.filas)} ({_signo(cambio)})"),
                ("Clientes nuevos", a.clientes_nuevos / a.filas_mes_anterior, _entero(a.clientes_nuevos)),
                ("Clientes que ya no están", a.clientes_que_no_estan / a.filas_mes_anterior,
                 _entero(a.clientes_que_no_estan))):
            filas.append((a.foto_mes, chequeo, texto, f"hasta {_porcentaje(CAMBIO_CLIENTES, 0)} del mes anterior",
                          "amarillo" if valor > CAMBIO_CLIENTES else "verde"))
        filas.append((a.foto_mes, "Clientes repetidos", _entero(a.duplicados), "0", "rojo" if a.duplicados else "verde"))
        tipos = roturas_[roturas_["foto_mes"] == a.foto_mes].groupby("tipo_rotura")["columna"].nunique()
        for chequeo, cuales in (
                ("Columnas que faltan o sobran", ("faltante", "extra")),
                ("Columnas con otro tipo de dato", ("tipo_no_convertible",)),
                ("Columnas enteras en cero o vacías", ("toda_cero", "toda_nula", "sigue_nula")),
                ("Columnas con un solo valor", ("constante",)),
                ("Saltos de ceros o de nulos", ("salto_ceros", "salto_nulos")),
                ("Cambios de escala", ("cambio_escala",))):
            n = int(sum(tipos.get(t, 0) for t in cuales))
            filas.append((a.foto_mes, chequeo, _entero(n), "0",
                          "verde" if n == 0 else "rojo" if n >= AVALANCHA_REPARACIONES else "amarillo"))
    return pd.DataFrame(filas, columns=["foto_mes", "chequeo", "valor", "umbral", "nivel"])


def patrones_rotas(reparaciones: pd.DataFrame) -> list[tuple[list[str], dict[int, str]]]:
    """Agrupa las variables que se rompieron igual en los mismos meses: (variables, {mes: tipo}).

    Si 45 variables llegaron en cero solo en 202006, son un mismo problema: una fila, no 45.
    Primero las que fallaron en más meses; después, los grupos más grandes.
    """
    grupos: dict[tuple, list[str]] = {}
    for columna, g in reparaciones.groupby("columna"):
        patron = tuple(sorted((int(m), tipo) for m, tipo in zip(g["foto_mes"], g["tipo"])))
        grupos.setdefault(patron, []).append(str(columna))
    orden = sorted(grupos.items(), key=lambda x: (-len(x[0]), -len(x[1]), x[0]))
    return [(sorted(variables), dict(patron)) for patron, variables in orden]


def sospechosas(drift_marcado: pd.DataFrame, reparaciones: pd.DataFrame) -> pd.DataFrame:
    """Variables raras que `reparar` no toca: solo mira columnas enteras rotas respecto del mes anterior.

    Dos casos: sigue 100 % nula del mes anterior (se rompió antes y no volvió), o sus nulos
    suben de golpe sin llegar al 100 %.
    """
    columnas = ["foto_mes", "variable", "nulos_antes", "nulos_ahora", "lectura"]
    if drift_marcado.empty or "nulos_actual" not in drift_marcado.columns:
        return pd.DataFrame(columns=columnas)
    reparadas = set(zip(reparaciones["foto_mes"].astype(int), reparaciones["columna"]))
    base = drift_marcado[drift_marcado["contra"] != "mes_anterior"]
    siempre_nulas = set(base.loc[base["nulos_ref"] >= 1, "variable"])  # ya eran nulas en 2019: no es nuevo
    filas = []
    for d in drift_marcado[drift_marcado["contra"] == "mes_anterior"].itertuples(index=False):
        if (int(d.foto_mes), d.variable) in reparadas or d.variable in siempre_nulas:
            continue
        if d.nulos_actual >= 1 and d.nulos_ref >= 1:
            lectura = "sigue 100 % nula desde el mes anterior"
        elif d.nulos_actual - d.nulos_ref >= SALTO_NULOS:
            lectura = f"los nulos suben {(d.nulos_actual - d.nulos_ref) * 100:.0f} puntos"
        else:
            continue
        filas.append((int(d.foto_mes), d.variable, d.nulos_ref, d.nulos_actual, lectura))
    return pd.DataFrame(filas, columns=columnas).sort_values(["foto_mes", "variable"], ignore_index=True)


def resumen_datos(reparaciones: pd.DataFrame, drift: pd.DataFrame) -> pd.DataFrame:
    """Por mes: variables, reparadas (cantidad, % y por tipo) y nulos después de reparar."""
    base = drift[drift["contra"].astype(str) != "mes_anterior"]  # una fila por variable y mes
    t = pd.DataFrame({"foto_mes": sorted(int(m) for m in base["foto_mes"].unique())})
    if t.empty:
        return t
    t["variables"] = t["foto_mes"].map(base.groupby("foto_mes")["variable"].nunique())
    t["reparadas"] = t["foto_mes"].map(reparaciones.groupby("foto_mes").size()).fillna(0).astype(int)
    t["pct_reparadas"] = t["reparadas"] / t["variables"]
    if len(reparaciones):
        por_tipo = reparaciones.groupby(["foto_mes", "tipo"]).size().unstack(fill_value=0)
        for tipo in por_tipo.columns:
            t[tipo] = t["foto_mes"].map(por_tipo[tipo]).fillna(0).astype(int)
    if "nulos_actual" in base.columns:  # los meses procesados antes de guardarlo no lo tienen
        g = base.groupby("foto_mes")["nulos_actual"]
        t["pct_nulos_medio"] = t["foto_mes"].map(g.mean())
        t["variables_100_nulas"] = t["foto_mes"].map(g.apply(lambda s: int((s >= 1).sum())))
    return t


# --- Scores --------------------------------------------------------------------

def salto_score(scores: pd.DataFrame, estrategia: str) -> pd.Series:
    """p50 del mes / mediana de p50 de los meses anteriores (de la estrategia dada)."""
    s = scores[scores["estrategia"] == estrategia].sort_values("foto_mes")
    p50 = s.set_index("foto_mes")["p50"]
    return pd.Series({int(m): p50.iloc[i] / p50.iloc[:i].median() for i, m in enumerate(p50.index) if i > 0},
                     dtype=float)


def lectura_jaccard(solapamiento: pd.DataFrame) -> pd.DataFrame:
    """Agrega una lectura de cada par: ¿son redundantes? ¿cayó el solapamiento?"""
    t = solapamiento.sort_values(["estrategia_a", "estrategia_b", "foto_mes"]).copy()
    t["cambio"] = t.groupby(["estrategia_a", "estrategia_b"])["jaccard_top"].diff()
    lecturas = []
    for j, cambio in zip(t["jaccard_top"], t["cambio"]):
        texto = (f"redundantes: comparten {_porcentaje(j, 0)} de los enviados" if j >= JACCARD_REDUNDANTE
                 else f"comparten {_porcentaje(j, 0)} de los enviados")
        if pd.notna(cambio) and cambio <= -CAIDA_JACCARD:
            texto += f"; cae {_decimal(-cambio * 100, 1)} puntos contra el mes anterior"
        lecturas.append(texto)
    t["lectura"] = lecturas
    return t.drop(columns="cambio").sort_values(["foto_mes", "estrategia_a"]).reset_index(drop=True)


# --- Resultados con clase ------------------------------------------------------

def perdida_corte(maduras: pd.DataFrame) -> pd.DataFrame:
    """Gap de ganancia (óptima − real) y de envíos (elegidos − óptimo) por mes y estrategia."""
    t = maduras.copy()
    t["gap_ganancia"] = t["ganancia_optima"] - t["ganancia_real"]
    t["gap_envios"] = t["envios"] - t["envios_optimo"]
    t["gap_pct"] = t["gap_ganancia"] / t["ganancia_optima"].where(t["ganancia_optima"] > 0)
    t["lectura"] = np.select([t["gap_envios"] > 0, t["gap_envios"] < 0], ["sobre-envío", "sub-envío"],
                             "en el óptimo")
    return t


def metricas_campania(t: pd.DataFrame) -> pd.DataFrame:
    """Agrega lo que se lee de una campaña a partir de envíos, aciertos, BAJA_2 del mes y clientes.

    precision: de los enviados, cuántos se iban. captacion: de los que se iban, a cuántos se les
    envió. lift: cuántas veces mejor que elegir al azar (precisión / tasa de BAJA_2 del mes).
    """
    t = t.copy()
    t["precision"] = t["aciertos"] / t["envios"].where(t["envios"] > 0)
    t["captacion"] = t["aciertos"] / t["bajas_2"].where(t["bajas_2"] > 0)
    t["lift"] = t["precision"] / (t["bajas_2"] / t["clientes"]).where(t["bajas_2"] > 0)
    t["ganancia_por_envio"] = t["ganancia_real"] / t["envios"].where(t["envios"] > 0)
    return t


def es_retroactivo(mes) -> bool:
    """201911 y 201912 (ADR 0022): se puntuaron aparte, no son producción y caen en 2019, el año con
    el que se definieron los modelos y los cortes. Nunca se suman con los meses productivos."""
    return int(mes) < PRIMER_MES_PROHIBIDO


def normalizar(maduras: pd.DataFrame) -> pd.DataFrame:
    """Agrega la ganancia relativa a lo que el mes permitía ganar.

    Un mes con pocas BAJA_2 gana poco aunque el modelo acierte igual (202002: 213 contra 521 en 202001).
    - oráculo: enviarle a todas las BAJA_2 y a nadie más. Es inalcanzable, pero no depende del modelo.
    - óptima: lo máximo que podía dar el ranking de esa estrategia con el mejor corte.
    """
    t = maduras.copy()
    t["retroactivo"] = np.array([es_retroactivo(m) for m in t["foto_mes"]], dtype=bool)
    t["prevalencia"] = t["bajas_2"] / t["clientes"].where(t["clientes"] > 0)
    t["ganancia_oraculo"] = t["bajas_2"] * float(config.GANANCIA_ACIERTO)
    t["ganancia_relativa_oraculo"] = t["ganancia_real"] / t["ganancia_oraculo"].where(t["ganancia_oraculo"] > 0)
    t["ganancia_relativa_optima"] = t["ganancia_real"] / t["ganancia_optima"].where(t["ganancia_optima"] > 0)
    if "auc_baja2" not in t.columns:
        t["auc_baja2"] = np.nan
    return t


CON_ROTURAS, SIN_ROTURAS = "con variables rotas", "sin variables rotas"


def con_y_sin_roturas(maduras: pd.DataFrame, reparaciones: pd.DataFrame) -> pd.DataFrame:
    """Resultado de cada estrategia en los meses de producción medidos, según si llegaron variables rotas."""
    m = maduras[~maduras["retroactivo"]]
    rotos = set(reparaciones["foto_mes"].astype(int))
    if m.empty or not rotos:
        return pd.DataFrame(columns=["grupo", "estrategia", "meses"])
    g = (m.assign(grupo=np.where(m["foto_mes"].isin(rotos), CON_ROTURAS, SIN_ROTURAS))
         .groupby(["grupo", "estrategia"], as_index=False)
         .agg(meses=("foto_mes", "nunique"), bajas_2=("bajas_2", "sum"), aciertos=("aciertos", "sum"),
              ganancia_real=("ganancia_real", "sum"), ganancia_oraculo=("ganancia_oraculo", "sum")))
    g["captacion"] = g["aciertos"] / g["bajas_2"].where(g["bajas_2"] > 0)
    g["ganancia_relativa_oraculo"] = g["ganancia_real"] / g["ganancia_oraculo"].where(g["ganancia_oraculo"] > 0)
    return g


def meses_comunes(maduras: pd.DataFrame) -> list[int]:
    """Meses medidos que tienen TODAS las estrategias: los únicos que se pueden sumar y comparar."""
    if maduras.empty:
        return []
    n = maduras["estrategia"].nunique()
    por_mes = maduras.groupby("foto_mes")["estrategia"].nunique()
    return sorted(int(m) for m in por_mes[por_mes == n].index)


def acumulado_estrategias(maduras: pd.DataFrame) -> pd.DataFrame:
    """Una fila por estrategia, sumando solo los meses que tienen todas.

    Con los meses en común: una estrategia que arranca más tarde sumaría menos meses y parecería peor.
    """
    comunes = meses_comunes(maduras)
    if not comunes:
        return pd.DataFrame()
    m = normalizar(maduras[maduras["foto_mes"].isin(comunes)])
    t = (m.groupby("estrategia")
         .agg(meses=("foto_mes", "nunique"), clientes=("clientes", "sum"), bajas_2=("bajas_2", "sum"),
              envios=("envios", "sum"), aciertos=("aciertos", "sum"), ganancia_real=("ganancia_real", "sum"),
              ganancia_optima=("ganancia_optima", "sum"), auc=("auc", "mean"), auc_baja2=("auc_baja2", "mean"))
         .sort_values("ganancia_real", ascending=False, kind="stable").reset_index())
    # relativa = suma / suma, no el promedio de los meses
    return normalizar(metricas_campania(t).assign(foto_mes=max(comunes)))


def leer_comparacion(comparacion: pd.DataFrame) -> pd.DataFrame:
    """El acumulado de cada retadora contra la campeona, con su lectura según el intervalo."""
    t = comparacion[comparacion["foto_mes"] == 0].copy()
    lecturas = []
    for f in t.itertuples(index=False):
        if f.meses < MIN_MESES_RECOMENDAR:
            lecturas.append("faltan meses")
        elif f.ic_bajo > 0:
            lecturas.append("gana más")
        elif f.ic_alto < 0:
            lecturas.append("gana menos")
        else:
            lecturas.append("no se distinguen")
    t["lectura"] = lecturas
    return t.sort_values("diferencia", ascending=False, kind="stable").reset_index(drop=True)


def conclusion_comparacion(comparacion: pd.DataFrame) -> str:
    """¿Alguna retadora le gana a la campeona? Solo si todo su intervalo acumulado queda arriba de 0."""
    aviso = (" Es evidencia para discutir con el equipo, no una decisión: la campeona se cambia en produccion.yaml y las "
             "estrategias se definen con 2019.")
    t = leer_comparacion(comparacion)
    if t.empty:
        return ""
    campeona, meses = t["campeona"].iloc[0], int(t["meses"].max())
    if (t["lectura"] == "faltan meses").all():
        return (f"Todavía no se puede comparar: hay {meses} mes{'es' if meses > 1 else ''} de producción con clase y hacen "
                f"falta {MIN_MESES_RECOMENDAR}." + aviso)
    partes = []
    for f in t.itertuples(index=False):
        partes.append(f"{f.retadora} {f.lectura.replace('gana', 'ganó') if 'gana' in f.lectura else 'no se distingue'}"
                      if f.lectura != "faltan meses" else f"{f.retadora} tiene pocos meses")
        partes[-1] += (f" ({_millones_signo(f.diferencia)}, entre {_millones_signo(f.ic_bajo)} y "
                       f"{_millones_signo(f.ic_alto)})")
    mejores = t.loc[t["lectura"] == "gana más", "retadora"].tolist()
    inicio = (f"Conviene evaluar {mejores[0]} como campeona." if mejores else
              f"No hay motivo para cambiar la campeona ({campeona}).")
    return (f"{inicio} Contra ella, en {meses} meses de producción: {'; '.join(partes)}. Se sugiere un cambio solo si todo "
            f"el intervalo del {_porcentaje(BOOTSTRAP_CONFIANZA, 0)} queda arriba de 0." + aviso)


def tabla_meses(totales: pd.Series, scores: pd.DataFrame, maduras: pd.DataFrame, reparaciones: pd.DataFrame,
                campeona: str) -> pd.DataFrame:
    """Una fila por mes con lo que hay que saber de la campeona, se haya medido o no.

    `se_mide_con`: la clase de m se conoce al cargar m+2. `medido`: ya llegó. `cargado`: pasó por
    producción (201911 y 201912 se puntúan aparte, ADR 0022: no tienen tiempo ni reparaciones).
    """
    s = scores[scores["estrategia"] == campeona].set_index("foto_mes")
    m = metricas_campania(normalizar(maduras[maduras["estrategia"] == campeona])).set_index("foto_mes")
    t = pd.DataFrame({"foto_mes": sorted({int(x) for x in s.index} | {int(x) for x in totales.index})})
    mes = t["foto_mes"]
    t["envios"] = mes.map(s["envios"])
    for columna in ("ganancia_real", "auc", "auc_baja2", "bajas_2", "captacion", "ganancia_oraculo", "ganancia_optima",
                    "ganancia_relativa_oraculo", "ganancia_relativa_optima"):
        t[columna] = mes.map(m[columna]).astype(float)
    t["retroactivo"] = [es_retroactivo(x) for x in mes]
    t["cargado"] = mes.isin(totales.index)
    t["rotas"] = mes.map(reparaciones.groupby("foto_mes").size()).fillna(0).where(t["cargado"])
    t["segundos"] = mes.map(totales)
    t["medido"] = mes.isin(m.index)
    t["se_mide_con"] = [sumar_meses(x, 2) for x in mes]
    return t


COLUMNAS_SENALES = ["senal", "foto_mes", "valor", "umbral", "activa", "detalle"]


def senales_reentreno(maduras: pd.DataFrame, reparaciones: pd.DataFrame, campeona: str, psi_score: pd.DataFrame,
                      esperado: pd.DataFrame) -> pd.DataFrame:
    """Las tres señales de que el modelo se está quedando viejo, para la campeona.

    - El AUC cae. Es la más directa, pero llega dos meses tarde.
    - El score se mueve respecto de 201911–201912. Se sabe el mismo día.
    - Las bajas esperadas se alejan de las reales. También necesita la clase.
    Se sacan los meses con una avalancha de columnas rotas: ahí falla el dato, y reentrenar no lo arregla.
    """
    rotos = reparaciones.groupby("foto_mes").size()
    rotos = set(rotos[rotos >= AVALANCHA_REPARACIONES].index)

    def de_la_campeona(t, columna):
        if t.empty or columna not in t.columns:
            return pd.DataFrame(columns=["foto_mes", columna])
        return t[(t["estrategia"] == campeona) & ~t["foto_mes"].isin(rotos)].dropna(subset=[columna]).sort_values("foto_mes")

    filas = []
    auc = "auc_baja2" if "auc_baja2" in maduras.columns and maduras["auc_baja2"].notna().any() else "auc"
    s = de_la_campeona(maduras, auc)
    if len(s) >= MIN_MESES_RECOMENDAR:
        mes, ultimo, previo = int(s["foto_mes"].iloc[-1]), s[auc].iloc[-1], s[auc].iloc[:-1].mean()
        filas.append(("AUC", mes, previo - ultimo, CAIDA_AUC, previo - ultimo > CAIDA_AUC,
                      f"{_decimal(ultimo, 3)}, contra {_decimal(previo, 3)} de promedio en los meses anteriores "
                      f"(avisa si cae más de {_decimal(CAIDA_AUC)})"))
    s = de_la_campeona(psi_score, "psi_referencia")
    if len(s):
        mes, valor = int(s["foto_mes"].iloc[-1]), float(s["psi_referencia"].iloc[-1])
        filas.append(("Score", mes, valor, PSI_ALTO, valor > PSI_ALTO,
                      f"PSI {_decimal(valor, 3)} contra 201911 y 201912 (avisa si pasa de {_decimal(PSI_ALTO)})"))
    s = de_la_campeona(esperado, "desvio_bajas")
    if len(s):
        u = s.iloc[-1]
        filas.append(("Bajas esperadas", int(u["foto_mes"]), float(u["desvio_bajas"]), DESVIO_BAJAS,
                      abs(u["desvio_bajas"]) > DESVIO_BAJAS,
                      f"esperaba {_entero(u['bajas_esperadas'])} bajas y hubo {_entero(u['bajas_reales'])} "
                      f"({_signo(u['desvio_bajas'])}; avisa si se aleja más de {_porcentaje(DESVIO_BAJAS, 0)})"))
    return pd.DataFrame(filas, columns=COLUMNAS_SENALES)


def conviene_reentrenar(senales: pd.DataFrame) -> bool:
    """El AUC solo alcanza: dice que ordena peor. Las otras dos son indirectas: hacen falta las dos juntas."""
    activas = set(senales.loc[senales["activa"].astype(bool), "senal"])
    return "AUC" in activas or len(activas) >= 2


def lectura_reentreno(senales: pd.DataFrame) -> str:
    if "AUC" not in set(senales["senal"]):
        return f"¿Reentrenar? Todavía no se sabe: hacen falta {MIN_MESES_RECOMENDAR} meses medidos."
    n = int(senales["activa"].astype(bool).sum())
    if conviene_reentrenar(senales):
        return f"¿Reentrenar? Conviene evaluarlo: {n} de {len(senales)} señales encendidas."
    if n:
        cual = senales.loc[senales["activa"].astype(bool), "senal"].iloc[0].lower()
        return (f"¿Reentrenar? Todavía no: el modelo sigue ordenando bien. Hay una señal encendida ({cual}) para seguir de "
                f"cerca.")
    return "¿Reentrenar? No hay señal de que haga falta."


# --- Operación -----------------------------------------------------------------

def tabla_tiempos(corridas: pd.DataFrame, tiempo: Tiempo) -> pd.DataFrame:
    """Por mes: total, si cumple el límite y cuál fue el paso más lento."""
    filas = []
    for mes, g in corridas.groupby("foto_mes"):
        por_paso = g.groupby("paso")["segundos"].last()
        if "total" not in por_paso:
            continue
        pasos = por_paso.drop("total")
        filas.append((int(mes), float(por_paso["total"]), bool(por_paso["total"] <= tiempo.limite_s),
                      f"{pasos.idxmax()} ({_mmss(pasos.max())})" if len(pasos) else "—"))
    return pd.DataFrame(filas, columns=["foto_mes", "segundos", "cumple", "paso_mas_lento"])


def tendencia_pasos(corridas: pd.DataFrame, limite: float) -> pd.DataFrame:
    """Pendiente lineal (s/mes) de cada paso y en cuántos meses comprometería el límite.

    `meses_hasta_limite`: si solo ese paso siguiera creciendo a ese ritmo, en cuántos meses se
    comería el margen que hoy queda (límite − total del último mes). Para `total`, es la
    proyección directa. Hace falta al menos 3 meses para que la recta signifique algo.
    """
    columnas = ["paso", "ultimo_s", "pendiente_s_mes", "meses_hasta_limite"]
    piv = corridas.pivot_table(index="foto_mes", columns="paso", values="segundos", aggfunc="last").sort_index()
    if len(piv) < 3 or "total" not in piv.columns:
        return pd.DataFrame(columns=columnas)
    x = np.arange(len(piv), dtype=float)  # meses consecutivos: el ledger obliga a procesar en orden
    margen = max(limite - piv["total"].iloc[-1], 0.0)  # si el total ya pasó el límite, faltan 0 meses
    filas = []
    for paso in piv.columns:
        y = piv[paso]
        ok = y.notna().to_numpy()
        if ok.sum() < 3:
            continue  # p. ej. `reporte` del mes en curso: no se puede medir desde adentro
        pendiente = float(np.polyfit(x[ok], y.to_numpy()[ok], 1)[0])
        # menos de 1 ms por mes es "no crece" (polyfit deja ~1e-15 en un paso constante)
        crece = pendiente > NO_CRECE
        filas.append((paso, float(y[ok].iloc[-1]), pendiente, margen / pendiente if crece else np.inf))
    return pd.DataFrame(filas, columns=columnas).sort_values("pendiente_s_mes", ascending=False,
                                                             ignore_index=True)


# --- Alertas -------------------------------------------------------------------

def alertas(corridas: pd.DataFrame, reparaciones: pd.DataFrame, drift_marcado: pd.DataFrame,
            scores: pd.DataFrame, maduras: pd.DataFrame, campeona: str, tiempo: Tiempo,
            contagio: pd.DataFrame | None = None, senales: pd.DataFrame | None = None) -> pd.DataFrame:
    """Una fila por alerta: foto_mes, nivel (rojo/amarillo), tipo, etiqueta corta y mensaje."""
    filas = []

    def alerta(mes, nivel, tipo, etiqueta, mensaje):
        filas.append({"foto_mes": int(mes), "nivel": nivel, "tipo": tipo, "etiqueta": etiqueta,
                      "mensaje": mensaje})

    totales = corridas[corridas["paso"] == "total"].groupby("foto_mes")["segundos"].last()
    for mes, s in totales.items():
        # Pasar el límite incumple la consigna; pasar el margen todavía cumple, pero sin aire (ADR 0018)
        if s > tiempo.limite_s:
            alerta(mes, "rojo", "tiempo", f"SUPERA {tiempo.limite_s // 60} MIN",
                   f"tardó {_mmss(s)}: supera el límite de {_mmss(tiempo.limite_s)}")
        elif s > tiempo.margen_s:
            alerta(mes, "amarillo", "tiempo", "SIN MARGEN",
                   f"tardó {_mmss(s)}: pasó los {_mmss(tiempo.margen_s)} de trabajo planificado "
                   f"(el límite es {_mmss(tiempo.limite_s)})")

    n_reparadas = reparaciones.groupby("foto_mes").size()
    artefactos = drift_marcado[drift_marcado["artefacto"]].groupby("foto_mes")["variable"].nunique()
    saltos = salto_score(scores, campeona)
    meses = sorted({int(m) for m in totales.index} | {int(m) for m in n_reparadas.index}
                   | {int(m) for m in drift_marcado["foto_mes"]})
    for mes in meses:
        r, a, salto = int(n_reparadas.get(mes, 0)), int(artefactos.get(mes, 0)), saltos.get(mes)
        hay_salto = salto is not None and not (1 / SALTO_SCORE <= salto <= SALTO_SCORE)
        if r >= AVALANCHA_REPARACIONES and a >= MIN_ARTEFACTOS and hay_salto:
            # Las tres señales juntas: el problema está en el archivo, no en el modelo.
            alerta(mes, "rojo", "calidad_datos", "CALIDAD DE DATOS",
                   f"{r} columnas reparadas, {a} variables con PSI que es artefacto de la reparación y "
                   f"p50 del score {_decimal(salto, 1)}× lo habitual: es un problema de datos, no drift del modelo. "
                   f"Los envíos de este mes son poco confiables.")
        else:
            if r >= AVALANCHA_REPARACIONES:
                alerta(mes, "rojo", "reparaciones", f"{r} REPARACIONES", f"{r} columnas reparadas (avalancha)")
            elif r >= 1:
                alerta(mes, "amarillo", "reparaciones", f"{r} REPARACIONES", f"{r} columnas reparadas")
            if hay_salto:
                alerta(mes, "amarillo", "score", "SALTO DE SCORE",
                       f"p50 del score de {campeona} {_decimal(salto)}× la mediana de los meses anteriores")
        d = drift_marcado[(drift_marcado["foto_mes"] == mes) & ~drift_marcado["artefacto"]
                          & (drift_marcado["psi"] > PSI_ALTO)]
        if "importancia" in d.columns:  # las que casi no pesan en el modelo quedan en la tabla, sin alerta
            d = d[~(d["importancia"] < IMPORTANCIA_MINIMA)]
        parcial = d["rotura_parcial"].astype(bool) if "rotura_parcial" in d.columns else pd.Series(False, index=d.index)
        for g, tipo, etiqueta, texto in (
                (d[parcial], "rotura_parcial", "POSIBLE ROTURA PARCIAL",
                 "con un cambio fuerte el mismo mes en que se rompieron otras de su familia"),
                (d[~parcial & ~d["recurrente"]], "drift", "DRIFT REAL",
                 f"con un cambio fuerte (PSI mayor a {_decimal(PSI_ALTO)}) que no venía de antes")):
            if g.empty:
                continue
            top = g.groupby("variable")[["psi", *(["importancia"] if "importancia" in g.columns else [])]].max()
            orden = top["psi"] * (top["importancia"].fillna(1) if "importancia" in top.columns else 1)
            top = top.loc[orden.sort_values(ascending=False, kind="stable").index]
            lista = ", ".join(f"{v} (PSI {_decimal(f['psi'])}"
                              + (f", peso {_porcentaje(f['importancia'])})" if pd.notna(f.get("importancia")) else ")")
                              for v, f in top.head(5).iterrows())
            alerta(mes, "amarillo", tipo, etiqueta, f"{len(top)} variable{'s' if len(top) > 1 else ''} {texto}: {lista}")

    if senales is not None and conviene_reentrenar(senales) and len(totales):
        activas = senales[senales["activa"].astype(bool)]
        # va en el último mes cargado: es una decisión de ahora, no de cuando se originó cada señal
        alerta(totales.index.max(), "amarillo", "reentreno", "EVALUAR REENTRENO",
               "; ".join(f"{f.senal} en {f.foto_mes}: {f.detalle}" for f in activas.itertuples(index=False)))
    if contagio is not None and len(contagio):
        c = contagio[(contagio["estrategia"] == campeona) & (contagio["importancia_recientes"] >= CONTAGIO_ALTO)]
        for f in c.itertuples(index=False):
            alerta(f.foto_mes, "amarillo", "contagio", "HISTORIA ROTA",
                   f"{f.recientes} features de este mes usan valores tratados de {f.mes_roto}, que llegó roto "
                   f"(estrategia {campeona}); pesan el {_porcentaje(f.importancia_recientes)} del modelo")
    if len(maduras):
        c = perdida_corte(maduras)
        for _, f in c[c["estrategia"] == campeona].iterrows():
            if f["gap_pct"] > PERDIDA_CORTE:
                alerta(f["foto_mes"], "amarillo", "corte", "PÉRDIDA POR CORTE",
                       f"se enviaron {_entero(f['envios'])} con óptimo en {_entero(f['envios_optimo'])} "
                       f"({f['lectura']}): "
                       f"se perdieron {_millones(f['gap_ganancia'])}, el {_porcentaje(f['gap_pct'], 0)} de la ganancia óptima")
    t = pd.DataFrame(filas, columns=COLUMNAS_ALERTAS)
    t["accion"] = t["tipo"].map(ACCIONES)
    t["_orden"] = t["nivel"].map(NIVELES)
    return t.sort_values(["foto_mes", "_orden"], ascending=[True, False], kind="stable").drop(
        columns="_orden").reset_index(drop=True)


def semaforo(alertas_: pd.DataFrame, mes: int) -> str:
    """El peor nivel entre las alertas del mes ("verde" si no hay ninguna)."""
    niveles = alertas_.loc[alertas_["foto_mes"] == mes, "nivel"]
    return max(niveles, key=NIVELES.get) if len(niveles) else "verde"
