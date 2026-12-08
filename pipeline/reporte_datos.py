"""Tablas que el reporte calcula por su cuenta, leyendo lo que el pipeline ya guardó.

No cambia ningún dato, score ni envío: corre al final del mes, dentro del paso `reporte`. Las
reglas de lectura (umbrales, alertas, textos) están en reporte_metricas.py y el dibujo en
reporte.py; acá solo se leen los almacenes y se arman tablas.

Si una tabla no se puede calcular, el mes no se frena: queda vacía, y el reporte dice cuál falta y
por qué. La salida del mes ya está escrita cuando se llega acá.
"""
import io
import json
import re
from pathlib import Path
from typing import Callable

import duckdb
import numpy as np
import pandas as pd

from comun import config, features_br, metricas
from comun.almacen import Almacen, Almacenes
from comun.catalogo import FES, bajar_archivo, leer_manifiesto
from comun.features import corrected_expression, qi
from comun.huellas import huella_archivo
from comun.meses import sumar_meses
from pipeline import ledger
from pipeline.config_produccion import ConfigProduccion
from pipeline.drift import _proporciones, psi
from pipeline.reparar import CLAVES
from pipeline.reporte_metricas import CAMBIO_ESCALA, SALTO_CEROS, VARIABLES_FECHA, es_retroactivo
from pipeline.reporte_metricas import BOOTSTRAP_B, BOOTSTRAP_CONFIANZA

# Lo que se calcula una vez por mes y se guarda (no cambia al llegar meses nuevos). Si cambia la
# forma de calcularlo, se sube la versión y se recalcula todo. `operar reset` borra metricas/ entero.
CACHE = "metricas/reporte/v1/"


def _leer(almacen: Almacen, rel: str, columnas: list[str] | None = None) -> pd.DataFrame:
    return pd.read_parquet(io.BytesIO(almacen.leer_bytes(rel)), columns=columnas)


def _escribir(almacen: Almacen, rel: str, df: pd.DataFrame) -> None:
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    almacen.escribir_bytes(rel, buf.getvalue())


# --- Modelos: qué variables usan y qué hacen con un nulo -------------------------

# De qué columnas del archivo sale cada variable de negocio del FE (comun/features.py)
_PAYROLL = ("mpayroll", "mpayroll2")
_PRESTAMOS = ("mprestamos_personales", "mprestamos_prendarios", "mprestamos_hipotecarios")
NEGOCIO = {"c_payrroll": ("cpayroll_trx", "cpayroll2_trx"), "m_payroll": _PAYROLL, "m_prestamos": _PRESTAMOS,
           "balance_net": ("mpasivos_margen", "mactivos_margen"),
           "ratio_prestamos_payroll": _PRESTAMOS + _PAYROLL, "ratio_saldo_payroll": ("mcuentas_saldo",) + _PAYROLL}
_DERIVADA = re.compile(r"_(lag_[12]|delta_[12]|hist_(?:max|min|media|pendiente))$")


def origen(feature: str) -> tuple[tuple[str, ...], str]:
    """'mpayroll_lag_1' → (('mpayroll',), 'lag_1'): las columnas de origen y la transformación ('' = el mes)."""
    nombre = feature.removesuffix("_missing")
    m = _DERIVADA.search(nombre)
    base = nombre[:m.start()] if m else nombre
    return NEGOCIO.get(base, (base,)), m.group(1) if m else ""


def leer_arboles(lineas) -> tuple[dict[str, float], dict[str, bool]]:
    """De un modelo LightGBM en texto: ganancia por feature y si lee un nulo como 0.

    LightGBM guarda en cada corte cómo tratar el faltante (bits 2 y 3 de decision_type). Si la feature
    no tuvo nulos al entrenar, es 0 ("ninguno") y un nulo se reemplaza por 0 al puntuar. Si tuvo, es 2:
    el nulo va por la rama que el árbol aprendió.
    """
    nombres, gain, como_cero, cortes = [], {}, {}, []
    for linea in lineas:
        clave, _, valor = linea.rstrip("\n").partition("=")
        if clave == "feature_names":
            nombres = valor.split(" ")
        elif clave == "split_feature":
            cortes = [nombres[int(i)] for i in valor.split()]
        elif clave == "split_gain":
            for f, g in zip(cortes, valor.split()):
                gain[f] = gain.get(f, 0.0) + float(g)
        elif clave == "decision_type":
            for f, d in zip(cortes, valor.split()):
                como_cero[f] = como_cero.get(f, True) and (int(d) >> 2) & 3 == 0
    return gain, como_cero


def info_modelo(al: Almacenes, ref: str, trabajo: Path) -> dict:
    """Importancia de las features de un modelo y cómo trata los faltantes. Se calcula una vez por versión."""
    rel = f"{CACHE}modelos/{ref}.json"
    if al.datos.existe(rel):
        return json.loads(al.datos.leer_bytes(rel))
    m = leer_manifiesto(al.modelos, ref)
    gain, lecturas = {}, {}
    for nombre in sorted(n for n in m.archivos if n.endswith(".txt")):  # un archivo por semilla
        with open(bajar_archivo(al.modelos, ref, m, nombre, trabajo / "reporte_modelos"), encoding="utf-8") as f:
            g, cero = leer_arboles(f)
        for k, v in g.items():
            gain[k] = gain.get(k, 0.0) + v
        for k, v in cero.items():
            lecturas.setdefault(k, []).append(v)
    total = sum(gain.values()) or 1.0
    info = {"fe_version": m.fe_version, "importancia": {k: v / total for k, v in gain.items()},
            # qué parte de las semillas que usan la feature lee un nulo como 0
            "nulo_como_cero": {k: sum(v) / len(v) for k, v in lecturas.items()},
            "estimadas": [], "rellenos": {}}
    if FES[m.fe_version] is not None:  # el FE imputa: qué columnas estima y cuáles rellena con un valor fijo
        art = features_br.cargar_imputador(bajar_archivo(al.modelos, ref, m, FES[m.fe_version],
                                                         trabajo / "reporte_modelos"))
        info["estimadas"] = [str(c) for c in art["columnas_regresion"]]
        info["rellenos"] = {str(k): float(v) for k, v in art["rellenos_constantes_y_categorias"].items()}
    al.datos.escribir_bytes(rel, json.dumps(info).encode())
    return info


def info_estrategias(al: Almacenes, cfg: ConfigProduccion, trabajo: Path) -> dict[str, dict]:
    """La info de cada estrategia: la de su modelo o, si promedia varios, el promedio de cada medida."""
    infos = {}
    for e in cfg.estrategias.values():
        partes = [info_modelo(al, ref, trabajo) for ref in e.modelos]
        info = dict(partes[0])
        for campo in ("importancia", "nulo_como_cero") if len(partes) > 1 else ():
            con_campo: dict[str, list] = {}
            for p in partes:
                for k, v in p[campo].items():
                    con_campo.setdefault(k, []).append(v)
            # importancia: un modelo que no usa la feature aporta 0; la lectura del nulo, solo quienes la usan
            info[campo] = {k: sum(v) / (len(partes) if campo == "importancia" else len(v))
                           for k, v in con_campo.items()}
        infos[e.id] = info
    return infos


# --- Calidad de datos ------------------------------------------------------------

def tratamiento(reparaciones: pd.DataFrame, infos: dict[str, dict], clientes: dict[int, int]) -> pd.DataFrame:
    """Qué hizo cada estrategia con cada variable rota: una fila por mes, estrategia y columna.

    `reparar` deja igual la columna para todas (en nulo); la diferencia está después, en el FE y en los
    modelos de cada una. Los códigos se explican en reporte_metricas.TRATAMIENTOS.
    """
    filas = []
    for r in reparaciones.itertuples(index=False):
        for estrategia, info in infos.items():
            como_cero = info["nulo_como_cero"].get(r.columna)
            if r.regla == "descartar":
                que = "descartada"
            elif r.columna in info["estimadas"]:
                que = "estimada"
            elif r.columna in info["rellenos"]:
                que = "relleno_fijo"
            elif como_cero is None:
                que = "sin_uso"
            else:
                que = "nulo_como_cero" if como_cero == 1 else "nulo" if como_cero == 0 else "nulo_mixto"
            filas.append((int(r.foto_mes), estrategia, r.columna, r.tipo, que, clientes.get(int(r.foto_mes))))
    return pd.DataFrame(filas, columns=["foto_mes", "estrategia", "columna", "tipo_rotura", "tratamiento",
                                        "filas_afectadas"])


def contagio(reparaciones: pd.DataFrame, infos: dict[str, dict], meses: list[int]) -> pd.DataFrame:
    """Features de un mes que usan valores de un mes anterior que llegó roto, por estrategia.

    lag_1 y delta_1 miran el mes anterior; lag_2 y delta_2, dos meses atrás; los hist_*, toda la historia.
    Solo cuentan las features que el modelo usa. `recientes`: las que no son hist_*.
    """
    rotas: dict[int, set] = {}
    for r in reparaciones[reparaciones["regla"] != "descartar"].itertuples(index=False):
        rotas.setdefault(int(r.foto_mes), set()).add(r.columna)
    filas = []
    for estrategia, info in infos.items():
        origenes = {f: origen(f) for f, g in info["importancia"].items() if g > 0}
        for mes in meses:
            for roto, columnas in rotas.items():
                if roto >= mes:
                    continue
                miran = {f"{t}_{n}" for n in (1, 2) if sumar_meses(mes, -n) == roto for t in ("lag", "delta")}
                afectadas = [f for f, (cols, t) in origenes.items()
                             if columnas & set(cols) and (t in miran or t.startswith("hist_"))]
                recientes = [f for f in afectadas if origenes[f][1] in miran]
                filas.append((mes, estrategia, roto, len(columnas), len(afectadas), len(recientes),
                              sum(info["importancia"][f] for f in afectadas),
                              sum(info["importancia"][f] for f in recientes)))
    return pd.DataFrame(filas, columns=["foto_mes", "estrategia", "mes_roto", "columnas_rotas", "features",
                                        "recientes", "importancia", "importancia_recientes"])


def perfil(df: pd.DataFrame) -> pd.DataFrame:
    """Por columna: proporción de nulos y de ceros, mediana, p99 y si tiene más de un valor."""
    filas = {}
    for c in df.columns:
        if c in CLAVES:
            continue
        x = pd.to_numeric(df[c], errors="coerce").to_numpy(dtype=float, na_value=np.nan)
        v = x[~np.isnan(x)]
        p50, p99 = np.quantile(v, [0.5, 0.99]) if len(v) else (np.nan, np.nan)
        filas[c] = (1 - len(v) / max(len(x), 1), float((v == 0).sum()) / max(len(x), 1), p50, p99,
                    bool(len(v) and v.min() != v.max()))
    return pd.DataFrame.from_dict(filas, orient="index", columns=["nulos", "ceros", "p50", "p99", "varia"])


def saltos(antes: pd.DataFrame, ahora: pd.DataFrame, ya_rotas: set[str]) -> pd.DataFrame:
    """Roturas que `reparar` no busca, comparando dos perfiles. Solo avisa: no se toca el dato.

    - constante: pasó a tener un solo valor.
    - salto_ceros: la proporción de ceros sube SALTO_CEROS o más.
    - cambio_escala: la mediana o el p99 cambian CAMBIO_ESCALA veces o más (sin las fechas: se mueven solas).
    """
    filas = []
    for c in ahora.index.intersection(antes.index):
        a, b = antes.loc[c], ahora.loc[c]
        if c in ya_rotas or a["nulos"] >= 1 or b["nulos"] >= 1:
            continue  # ya está en el registro, o no hay con qué comparar
        if a["varia"] and not b["varia"]:
            filas.append((c, "constante", "valores distintos", 1.0, 1.0))
            continue
        if b["ceros"] - a["ceros"] >= SALTO_CEROS:
            filas.append((c, "salto_ceros", "suba de ceros", b["ceros"] - a["ceros"], SALTO_CEROS))
        if VARIABLES_FECHA.search(c):
            continue
        for medida in ("p50", "p99"):
            if a[medida] * b[medida] > 0:
                veces = max(b[medida] / a[medida], a[medida] / b[medida])
                if veces >= CAMBIO_ESCALA:
                    filas.append((c, "cambio_escala", f"veces que cambió {medida}", veces, CAMBIO_ESCALA))
                    break
    return pd.DataFrame(filas, columns=["columna", "tipo_rotura", "metrica", "valor", "umbral"])


def importancia(infos: dict[str, dict]) -> pd.DataFrame:
    """Peso de cada columna del archivo en cada estrategia: la suma del de sus features (suma 1).

    Una variable de negocio (p. ej. m_payroll) reparte su peso en partes iguales entre sus columnas.
    """
    filas = []
    for estrategia, info in infos.items():
        pesos: dict[str, float] = {}
        for f, g in info["importancia"].items():
            columnas = origen(f)[0]
            for c in columnas:
                pesos[c] = pesos.get(c, 0.0) + g / len(columnas)
        filas += [(estrategia, c, p) for c, p in sorted(pesos.items(), key=lambda x: (-x[1], x[0]))]
    return pd.DataFrame(filas, columns=["estrategia", "variable", "importancia"])


# --- Drift contra los meses de ajuste --------------------------------------------

ANULADA = 0.2  # el FE anuló más del 20 % de la columna en ese mes: llegó rota


def _corregir(df: pd.DataFrame) -> pd.DataFrame:
    """El mes con las correcciones del FE, como lo ve el modelo (el signo de mactivos_margen; nulo donde 2019
    traía un 0 falso)."""
    con = duckdb.connect()
    try:
        con.register("mes", df)
        return con.execute("SELECT " + ", ".join(f"{corrected_expression(c)} AS {qi(c)}" for c in df.columns)
                           + " FROM mes r").df()
    finally:
        con.close()


def _numeros(serie: pd.Series) -> np.ndarray:
    return serie.to_numpy(dtype=float, na_value=np.nan)


def referencia_ajuste(al: Almacenes, meses: list[int], n_bins: int = 10) -> dict[str, dict]:
    """Los bins de cada variable (cuantiles) y su proporción, con los meses de ajuste juntos.

    Si una variable llegó rota en un mes de 2019 (el FE la anula), ese mes no cuenta para ella: si no, la
    referencia tendría nulos que ningún mes sano tiene y daría drift siempre.
    """
    sanas: dict[str, list] = {}
    todas: dict[str, list] = {}
    for m in meses:
        crudo = _leer(al.datos, f"historia/reparado/foto_mes={m}/data.parquet")
        df = _corregir(crudo)
        for c in df.columns:
            if c in CLAVES:
                continue
            x = _numeros(df[c])
            todas.setdefault(c, []).append(x)
            if np.isnan(x).mean() - crudo[c].isna().mean() <= ANULADA:
                sanas.setdefault(c, []).append(x)
    ref = {}
    for c in list(todas):
        partes = todas.pop(c)  # pop: 8 meses de 150 columnas es más de 1 GB, se libera de a una
        x = np.concatenate(sanas.pop(c, partes))
        v = x[~np.isnan(x)]
        bordes = np.unique(np.quantile(v, np.linspace(0, 1, n_bins + 1)[1:-1])) if len(v) else np.array([])
        ref[c] = {"bordes": bordes.tolist(), "proporciones": _proporciones(x, bordes).tolist(),
                  "nulos": float(np.isnan(x).mean())}
    return ref


def drift_ajuste(actual: pd.DataFrame, ref: dict[str, dict]) -> pd.DataFrame:
    """El mismo PSI que drift.py, contra la referencia ya calculada (con las columnas de esa tabla)."""
    filas = []
    for c, r in ref.items():
        if c not in actual.columns:
            continue
        x = _numeros(actual[c])
        p_ref, p_act = np.array(r["proporciones"]), _proporciones(x, np.array(r["bordes"]))
        filas.append(("ajuste", c, float(np.sum((p_act - p_ref) * np.log(p_act / p_ref))), r["nulos"],
                      float(np.isnan(x).mean())))
    return pd.DataFrame(filas, columns=["contra", "variable", "psi", "nulos_ref", "nulos_actual"])


def meses_ajuste(al: Almacenes, cfg: ConfigProduccion) -> list[int]:
    """Los meses con los que se entrenó la campeona, según los manifiestos de sus modelos."""
    return sorted({int(m) for ref in cfg.estrategias[cfg.campeona].modelos
                   for m in leer_manifiesto(al.modelos, ref).meses_ajuste})


# --- Perfil de los enviados y trazabilidad -----------------------------------------

# Variables de negocio para contar a quiénes se les envía (nombre para leer)
PERFIL = {"cliente_antiguedad": "Antigüedad (meses)", "cproductos": "Productos", "mrentabilidad_annual":
          "Rentabilidad anual ($)", "mcuentas_saldo": "Saldo en cuentas ($)", "ctrx_quarter": "Transacciones del trimestre"}


def perfil_enviados(reparado: pd.DataFrame, scores_mes: pd.DataFrame) -> pd.DataFrame:
    """Mediana de cada variable de PERFIL entre los enviados y en el resto de la cartera, por estrategia.

    Mediana y no promedio: pocos clientes con montos enormes moverían el promedio de toda la cartera.
    """
    filas = []
    columnas = [c for c in PERFIL if c in reparado.columns]
    for estrategia, s in scores_mes.groupby("estrategia"):
        enviado = reparado[config.ID].isin(s.loc[s["enviar"] == 1, config.ID])
        a, b = reparado.loc[enviado, columnas], reparado.loc[~enviado, columnas]
        filas += [(estrategia, c, float(a[c].median()), float(b[c].median())) for c in columnas]
    return pd.DataFrame(filas, columns=["estrategia", "variable", "enviados", "resto"])


def detalle_corridas(al: Almacenes, cfg: ConfigProduccion, mes: int) -> pd.DataFrame:
    """Qué se corrió en cada mes, según el ledger: también los que fallaron o quedaron a medias.

    El mes en curso figura `ok`: si el reporte se está armando, la salida ya está escrita.
    """
    modelos = ", ".join(sorted({ref for e in cfg.estrategias.values() for ref in e.modelos}))
    filas = []
    for rel in al.datos.listar("ledger/"):
        r = json.loads(al.datos.leer_bytes(rel))
        m = int(r["mes"])
        estado = "ok" if m == mes else r["estado"]
        # la corrida en curso todavía no escribió su archivo en corridas/
        n = len(al.datos.listar(f"corridas/{m}/")) + (r["estado"] == "en_curso" and m == mes)
        detalle = f"falló en {r.get('paso')}: {r.get('error')}" if estado == "fallido" else ""
        filas.append((m, estado, int(n), modelos if estado == "ok" else None, detalle))
    return pd.DataFrame(filas, columns=["foto_mes", "estado", "corridas_ok", "modelos", "detalle"])


def _huella_entrada(al: Almacenes, mes: int, trabajo: Path) -> str | None:
    """sha256 del archivo de entrada: dice exactamente con qué archivo se procesó el mes."""
    rel = f"input/{mes}.csv"
    if not al.entrada.existe(rel):
        return None
    return huella_archivo(al.entrada.bajar(rel, trabajo / "reporte_entrada" / f"{mes}.csv"))


def _calcular_mes(al: Almacenes, mes: int, trabajo: Path, scores: pd.DataFrame, rotas: set[str],
                  ref: dict[str, dict]) -> dict[str, pd.DataFrame]:
    """Lo que se calcula una sola vez por mes: compara el archivo como llegó con el mes anterior."""
    crudo = _leer(al.datos, f"historia/crudo/foto_mes={mes}/data.parquet")
    reparado = _leer(al.datos, f"historia/reparado/foto_mes={mes}/data.parquet")
    previo = _leer(al.datos, f"historia/reparado/foto_mes={sumar_meses(mes, -1)}/data.parquet")
    ids, antes = set(crudo[config.ID]), set(previo[config.ID])
    archivo = pd.DataFrame([{
        "foto_mes": mes, "filas": len(crudo), "clientes": len(ids), "duplicados": len(crudo) - len(ids),
        "columnas": crudo.shape[1], "filas_mes_anterior": len(previo), "clientes_nuevos": len(ids - antes),
        "clientes_que_no_estan": len(antes - ids), "huella_entrada": _huella_entrada(al, mes, trabajo)}])
    return {"archivo": archivo, "saltos": saltos(perfil(previo), perfil(crudo), rotas).assign(foto_mes=mes),
            "drift_ajuste": drift_ajuste(_corregir(reparado), ref).assign(foto_mes=mes),
            "perfil_enviados": perfil_enviados(reparado, scores[scores["foto_mes"] == mes]).assign(foto_mes=mes)}


def por_mes(al: Almacenes, cfg: ConfigProduccion, mes: int, trabajo: Path, scores: pd.DataFrame,
            reparaciones: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Las tablas de _calcular_mes de todos los meses procesados, calculando solo lo que falta.

    El mes en curso se recalcula siempre, y los posteriores también: si se reprocesa uno del medio, el
    siguiente estaba comparado con la versión vieja.
    """
    ajuste = meses_ajuste(al, cfg)
    # La carpeta lleva los meses de ajuste: si cambia la campeona y con ella la referencia, se recalcula
    raiz = f"{CACHE}ajuste_{ajuste[0]}_{ajuste[-1]}_{len(ajuste)}/"
    if al.datos.existe(raiz + "referencia.json"):
        ref = json.loads(al.datos.leer_bytes(raiz + "referencia.json"))
    else:
        ref = referencia_ajuste(al, ajuste)
        al.datos.escribir_bytes(raiz + "referencia.json", json.dumps(ref).encode())
    partes: dict[str, list] = {}
    for m in sorted({mes} | set(ledger.meses_ok(al.datos))):
        carpeta = f"{raiz}foto_mes={m}/"
        guardadas = [r for r in al.datos.listar(carpeta) if r.endswith(".parquet")]
        if m < mes and guardadas:
            tablas = {r.split("/")[-1].removesuffix(".parquet"): _leer(al.datos, r) for r in guardadas}
        else:
            tablas = _calcular_mes(al, m, trabajo, scores, set(reparaciones.loc[reparaciones["foto_mes"] == m, "columna"]), ref)
            for nombre, df in tablas.items():
                _escribir(al.datos, f"{carpeta}{nombre}.parquet", df)
        for nombre, df in tablas.items():
            partes.setdefault(nombre, []).append(df)
    return {nombre: pd.concat([d for d in dfs if len(d)] or dfs[:1], ignore_index=True) for nombre, dfs in partes.items()}


# --- Scores ----------------------------------------------------------------------

def psi_score(scores: pd.DataFrame) -> pd.DataFrame:
    """Cuánto se movió la distribución del score de cada estrategia: contra el mes anterior y contra
    201911–201912. No se usan los meses de ajuste de los modelos: ahí el score es demasiado bueno."""
    filas = []
    for estrategia, s in scores.groupby("estrategia"):
        meses = {int(m): g["probabilidad"].to_numpy() for m, g in s.groupby("foto_mes")}
        retro = [p for m, p in meses.items() if es_retroactivo(m)]
        referencia = np.concatenate(retro) if retro else None
        for m, p in meses.items():
            previo = meses.get(sumar_meses(m, -1))
            filas.append((m, estrategia, np.nan if previo is None else psi(previo, p),
                          np.nan if referencia is None or es_retroactivo(m) else psi(referencia, p)))
    return pd.DataFrame(filas, columns=["foto_mes", "estrategia", "psi_mes_anterior", "psi_referencia"])


def esperado_y_real(scores: pd.DataFrame, clase: pd.DataFrame) -> pd.DataFrame:
    """Lo que el score anticipa apenas se puntúa y, cuando madura la clase, lo que pasó de verdad.

    La probabilidad p es de BAJA_1 o BAJA_2, los positivos del entrenamiento, no solo de BAJA_2. Por eso la
    suma de p se compara con las dos bajas, y la ganancia esperada (que paga cada baja como si fuera
    BAJA_2) queda muy por arriba de la real: se muestra así, con su sesgo a la vista.
    """
    c = clase.set_index([config.MES, config.ID])[config.CLASE]
    maduros = {int(m) for m, g in clase.groupby(config.MES) if g[config.CLASE].notna().all()}
    filas = []
    for (mes, estrategia), s in scores.groupby(["foto_mes", "estrategia"]):
        p, enviado = s["probabilidad"].to_numpy(), s["enviar"].to_numpy() == 1
        fila = {"foto_mes": int(mes), "estrategia": estrategia, "bajas_esperadas": p.sum(),
                "bajas_esperadas_enviados": p[enviado].sum(),
                "ganancia_esperada": (p[enviado] * config.GANANCIA_ACIERTO
                                      - (1 - p[enviado]) * config.COSTO_ESTIMULO).sum()}
        if int(mes) in maduros:
            real = s[config.ID].map(c.loc[mes])
            baja = real.isin(config.POSITIVOS_MODELO).to_numpy()
            baja2 = (real == config.POSITIVO_GANANCIA).to_numpy()
            fila |= {"bajas_reales": int(baja.sum()), "bajas_reales_enviados": int(baja[enviado].sum()),
                     "bajas_2_enviados": int(baja2[enviado].sum()),
                     "ganancia_real": float(np.where(baja2, config.GANANCIA_ACIERTO, -config.COSTO_ESTIMULO)[enviado].sum())}
        filas.append(fila)
    columnas = ["foto_mes", "estrategia", "bajas_esperadas", "bajas_esperadas_enviados", "ganancia_esperada",
                "bajas_reales", "bajas_reales_enviados", "bajas_2_enviados", "ganancia_real"]
    t = pd.DataFrame(filas).reindex(columns=columnas)
    reales = t["bajas_reales"].astype(float)
    t["desvio_bajas"] = t["bajas_esperadas"].astype(float) / reales.where(reales > 0) - 1
    return t


# --- Resultados con clase ------------------------------------------------------

def auc_baja2(scores: pd.DataFrame, clase: pd.DataFrame) -> pd.DataFrame:
    """AUC con positivos = BAJA_2 (lo que paga la campaña), por mes medido y estrategia.

    El de maduras.parquet usa BAJA_1 y BAJA_2, los positivos con los que se entrenó.
    """
    filas = []
    for mes, c in clase.groupby(config.MES):
        if c[config.CLASE].isna().any():
            continue  # todavía no maduró
        y = c.set_index(config.ID)[config.CLASE] == config.POSITIVO_GANANCIA
        for estrategia, s in scores[scores[config.MES] == mes].groupby("estrategia"):
            real = s[config.ID].map(y).astype(int)
            filas.append((int(mes), estrategia,
                          metricas.auc(real, s["probabilidad"]) if 0 < real.sum() < len(real) else float("nan")))
    return pd.DataFrame(filas, columns=["foto_mes", "estrategia", "auc_baja2"])


def comparar_con_campeona(scores: pd.DataFrame, clase: pd.DataFrame, campeona: str, b: int = BOOTSTRAP_B,
                          confianza: float = BOOTSTRAP_CONFIANZA) -> pd.DataFrame:
    """Ganancia de cada retadora menos la de la campeona, con su intervalo por bootstrap pareado.

    Se remuestrean los clientes de cada mes, con los envíos ya hechos. Los clientes a los que las dos les
    enviaron (o ninguna) no cambian la diferencia. Quedan cuatro grupos: lo envió una sola, y era BAJA_2 o no.
    Remuestrear n clientes con reposición es sortear cuántos caen en cada grupo (una multinomial): da lo
    mismo que sortear fila por fila y tarda milisegundos.

    Solo meses de producción con clase. La última fila de cada retadora (foto_mes = 0) es el acumulado.
    """
    c = clase.set_index([config.MES, config.ID])[config.CLASE]
    maduros = [int(m) for m, g in clase.groupby(config.MES) if g[config.CLASE].notna().all() and not es_retroactivo(m)]
    valor = np.array([config.GANANCIA_ACIERTO, -config.COSTO_ESTIMULO, -config.GANANCIA_ACIERTO, config.COSTO_ESTIMULO, 0.0])
    cola = (1 - confianza) / 2
    enviar = {(int(m), e): g.set_index(config.ID)["enviar"] == 1 for (m, e), g in scores.groupby(["foto_mes", "estrategia"])}
    filas = []
    for retadora in sorted(set(scores["estrategia"]) - {campeona}):
        total, sorteos, envios_comunes, envios_union = 0.0, np.zeros(b), 0, 0
        meses = [m for m in maduros if (m, retadora) in enviar and (m, campeona) in enviar]
        for mes in meses:
            r = enviar[(mes, retadora)]
            k = enviar[(mes, campeona)].reindex(r.index)
            baja2 = (c.loc[mes].reindex(r.index) == config.POSITIVO_GANANCIA).to_numpy()
            r, k = r.to_numpy(), k.to_numpy(dtype=bool)
            grupos = np.array([(r & ~k & baja2).sum(), (r & ~k & ~baja2).sum(), (k & ~r & baja2).sum(),
                               (k & ~r & ~baja2).sum(), (r == k).sum()])
            # La semilla lleva el mes: agregar o reprocesar un mes no cambia los intervalos de los otros
            rng = np.random.default_rng([config.SEMILLA, mes])
            del_mes = rng.multinomial(len(r), grupos / len(r), size=b) @ valor
            diferencia = float(grupos @ valor)
            comunes, union = int((r & k).sum()), int((r | k).sum())
            filas.append((mes, retadora, campeona, diferencia, *np.quantile(del_mes, [cola, 1 - cola]),
                          comunes / union if union else 1.0, 1))
            total, sorteos = total + diferencia, sorteos + del_mes
            envios_comunes, envios_union = envios_comunes + comunes, envios_union + union
        if meses:
            filas.append((0, retadora, campeona, total, *np.quantile(sorteos, [cola, 1 - cola]),
                          envios_comunes / envios_union if envios_union else 1.0, len(meses)))
    return pd.DataFrame(filas, columns=["foto_mes", "retadora", "campeona", "diferencia", "ic_bajo", "ic_alto",
                                        "jaccard", "meses"])


# --- Entrada ---------------------------------------------------------------------

def _clases(al: Almacenes, meses) -> pd.DataFrame:
    partes = [_leer(al.datos, f"historia/clase/foto_mes={int(m)}/data.parquet") for m in sorted(set(meses))]
    return pd.concat(partes, ignore_index=True)


def tablas_del_reporte(al: Almacenes, cfg: ConfigProduccion, mes: int, trabajo: Path, scores: pd.DataFrame,
                       maduras: pd.DataFrame, reparaciones: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Las tablas propias del reporte, por nombre (cada una termina como CSV al lado del HTML)."""
    tablas, faltan = {"maduras": maduras}, []
    productivos = sorted(int(m) for m in scores["foto_mes"].unique() if not es_retroactivo(m))

    leidas: list[pd.DataFrame] = []

    def clases() -> pd.DataFrame:  # la usan tres tablas: se lee una vez
        if not leidas:
            leidas.append(_clases(al, scores[config.MES]))
        return leidas[0]

    def intentar(nombre: str, calcular: Callable[[], dict[str, pd.DataFrame]]) -> None:
        try:
            tablas.update(calcular())
        except Exception as e:  # el reporte informa: no puede frenar un mes cuya salida ya está escrita
            print(f"reporte: no se pudo calcular {nombre}: {e!r}", flush=True)
            faltan.append((nombre, repr(e)))

    def de_los_modelos():
        infos = info_estrategias(al, cfg, trabajo)
        clientes = scores.groupby("foto_mes")[config.ID].nunique().to_dict()
        return {"importancia": importancia(infos), "tratamiento": tratamiento(reparaciones, infos, clientes),
                "contagio": contagio(reparaciones, infos, productivos)}

    intentar("AUC de BAJA+2", lambda: {"maduras": maduras.merge(
        auc_baja2(scores, clases()), on=["foto_mes", "estrategia"], how="left")})
    intentar("esperado contra real", lambda: {"esperado": esperado_y_real(scores, clases())})
    intentar("comparación con la campeona", lambda: {"comparacion_ic": comparar_con_campeona(
        scores, clases(), cfg.campeona)})
    intentar("cuánto se movió el score", lambda: {"psi_score": psi_score(scores)})
    intentar("tratamiento de cada estrategia", de_los_modelos)
    intentar("salud del archivo y drift contra el entrenamiento", lambda: por_mes(
        al, cfg, mes, trabajo, scores, reparaciones))
    intentar("corridas", lambda: {"detalle_corridas": detalle_corridas(al, cfg, mes)})
    tablas["no_disponible"] = pd.DataFrame(faltan, columns=["tabla", "motivo"])
    return tablas
