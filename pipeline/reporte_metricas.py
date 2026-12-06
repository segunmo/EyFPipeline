"""Lectura automática del reporte: artefactos de drift, alertas, tendencias y comparaciones.

Son funciones puras sobre las tablas que recibe el reporte (sin HTML ni gráficos), para poder
testearlas y explicarlas solas. `reporte.py` solo las dibuja.

Los umbrales están acá arriba, cada uno con su porqué. El reporte INFORMA, no decide: la
campeona se cambia en produccion.yaml, y las estrategias se definen con 2019 (HANDOFF §3).
"""
import numpy as np
import pandas as pd

from comun.meses import sumar_meses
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
GANA_FRACCION = 0.75         # para recomendar: gana en ≥ 75 % de los meses...
GANA_DIFERENCIA = 0.05       # ...y suma > 5 % más de ganancia real que la segunda
NO_CRECE = 1e-3              # s/mes: por debajo, un paso no crece (es ruido numérico del ajuste)

COLUMNAS_ALERTAS = ["foto_mes", "nivel", "tipo", "etiqueta", "mensaje"]
NIVELES = {"rojo": 2, "amarillo": 1, "verde": 0}


def _millones(x: float) -> str:
    """254650000 → '254,65M' (coma decimal, como en el resto de los documentos del equipo)."""
    return f"{x / 1e6:,.2f}M".replace(",", "X").replace(".", ",").replace("X", ".")


def _entero(x) -> str:
    """4500 → '4.500'."""
    return f"{int(x):,}".replace(",", ".")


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
        texto = (f"redundantes: comparten ≥ {JACCARD_REDUNDANTE:.0%} de los enviados" if j >= JACCARD_REDUNDANTE
                 else "eligen clientes distintos")
        if pd.notna(cambio) and cambio <= -CAIDA_JACCARD:
            texto += f"; cae {-cambio * 100:.1f} puntos contra el mes anterior"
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


def comparar_estrategias(maduras: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """Tabla por estrategia (ganancia total, meses ganados) y una recomendación prudente."""
    aviso = (" Es evidencia para discutir con el equipo, no una decisión: la campeona se cambia en "
             "produccion.yaml y las estrategias se definen con 2019.")
    if maduras.empty:
        return pd.DataFrame(), ""
    ganador = maduras.loc[maduras.groupby("foto_mes")["ganancia_real"].idxmax(), "estrategia"]
    t = (maduras.groupby("estrategia")
         .agg(meses=("foto_mes", "nunique"), ganancia_real=("ganancia_real", "sum"),
              ganancia_optima=("ganancia_optima", "sum"), auc_medio=("auc", "mean"))
         .join(ganador.value_counts().rename("meses_ganados")).fillna({"meses_ganados": 0})
         .sort_values("ganancia_real", ascending=False).reset_index())
    t["meses_ganados"] = t["meses_ganados"].astype(int)
    if len(t) < 2:
        return t, ""
    lider, segunda = t.iloc[0], t.iloc[1]
    n = int(maduras["foto_mes"].nunique())
    diferencia = (lider["ganancia_real"] - segunda["ganancia_real"]) / abs(segunda["ganancia_real"])
    detalle = (f"{lider['estrategia']} suma {_millones(lider['ganancia_real'] - segunda['ganancia_real'])} más "
               f"que {segunda['estrategia']} ({diferencia:.1%}) y gana {lider['meses_ganados']} de {n} meses.")
    if n < MIN_MESES_RECOMENDAR:
        texto = f"Sin evidencia suficiente: hay {n} meses con clase (hacen falta {MIN_MESES_RECOMENDAR}). {detalle}"
    elif lider["meses_ganados"] / n >= GANA_FRACCION and diferencia > GANA_DIFERENCIA:
        texto = f"Conviene {lider['estrategia']}: {detalle}"
    else:
        texto = (f"Sin evidencia suficiente: {detalle} Para recomendar se pide ganar ≥ {GANA_FRACCION:.0%} "
                 f"de los meses y por > {GANA_DIFERENCIA:.0%}.")
    return t, texto + aviso


# --- Operación -----------------------------------------------------------------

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
            scores: pd.DataFrame, maduras: pd.DataFrame, campeona: str, tiempo: Tiempo) -> pd.DataFrame:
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
                   f"p50 del score {salto:.1f}× lo habitual: es un problema de datos, no drift del modelo. "
                   f"Los envíos de este mes son poco confiables.")
        else:
            if r >= AVALANCHA_REPARACIONES:
                alerta(mes, "rojo", "reparaciones", f"{r} REPARACIONES", f"{r} columnas reparadas (avalancha)")
            elif r >= 1:
                alerta(mes, "amarillo", "reparaciones", f"{r} REPARACIONES", f"{r} columnas reparadas")
            if hay_salto:
                alerta(mes, "amarillo", "score", "SALTO DE SCORE",
                       f"p50 del score de {campeona} {salto:.2f}× la mediana de los meses anteriores")
        d = drift_marcado[(drift_marcado["foto_mes"] == mes) & ~drift_marcado["artefacto"]
                          & ~drift_marcado["recurrente"] & (drift_marcado["psi"] > PSI_ALTO)]
        if len(d):
            top = d.groupby("variable")["psi"].max().sort_values(ascending=False)
            lista = ", ".join(f"{v} ({p:.2f})" for v, p in top.head(5).items())
            alerta(mes, "amarillo", "drift", "DRIFT REAL",
                   f"{len(top)} variable{'s' if len(top) > 1 else ''} con PSI real > {PSI_ALTO} "
                   f"que no venía{'n' if len(top) > 1 else ''} alta{'s' if len(top) > 1 else ''}: {lista}")

    if len(maduras):
        c = perdida_corte(maduras)
        for _, f in c[c["estrategia"] == campeona].iterrows():
            if f["gap_pct"] > PERDIDA_CORTE:
                alerta(f["foto_mes"], "amarillo", "corte", "PÉRDIDA POR CORTE",
                       f"se enviaron {_entero(f['envios'])} con óptimo en {_entero(f['envios_optimo'])} "
                       f"({f['lectura']}): "
                       f"se perdieron {_millones(f['gap_ganancia'])}, el {f['gap_pct']:.0%} de la ganancia óptima")
    t = pd.DataFrame(filas, columns=COLUMNAS_ALERTAS)
    t["_orden"] = t["nivel"].map(NIVELES)
    return t.sort_values(["foto_mes", "_orden"], ascending=[True, False], kind="stable").drop(
        columns="_orden").reset_index(drop=True)


def semaforo(alertas_: pd.DataFrame, mes: int) -> str:
    """El peor nivel entre las alertas del mes ("verde" si no hay ninguna)."""
    niveles = alertas_.loc[alertas_["foto_mes"] == mes, "nivel"]
    return max(niveles, key=NIVELES.get) if len(niveles) else "verde"
