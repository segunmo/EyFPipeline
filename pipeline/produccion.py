"""El orquestador del mes: `python -m pipeline.produccion <yyyymm>` (ADR 0007).

Corre en orden, cada paso cronometrado y con una línea de log:

  reclamar → validar_entrada → reparar → agregar_historia → reconstruir_clase → imputar →
  features → drift → puntuar → elegir → madurar → reporte → cerrar

- reclamar: el ledger garantiza que el mes se procese una sola vez (ADR 0004).
- Cada estrategia usa modelos de un FE (ADR 0023): el mes calcula solo los FE que usan las
  estrategias activas, una vez cada uno. `imputar` solo trabaja si alguna usa Bayesian Ridge.
- Si un paso falla, el ledger queda `fallido` con el paso y el error, y el job sale con 1.
  La salida (`output/churn_<m>.csv`) se escribe recién después de puntuar todas las estrategias.
- Todo se lee y escribe a través de los almacenes (carpetas locales o gs://, ADR 0016):
  DuckDB y LightGBM trabajan sobre copias en un directorio temporal.

Corre igual en la notebook (carpetas bajo work/local) y en Cloud Run (variables EYF_*).
"""
import io
import json
import os
import sys
import tempfile
import time
import traceback
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

import duckdb
import pandas as pd

from comun import config
from comun.almacen import Almacen, Almacenes, almacenes_desde_entorno
from comun import features_br
from comun.catalogo import FES, bajar_archivo, cargar_modelo, leer_manifiesto
from comun.clase import clase_ternaria
from comun.features import FE_VERSION, calcular_features, huellas_columnas
from comun.meses import MESES_DASHBOARD, PRIMER_MES, sumar_meses, verificar_mes_produccion
from pipeline import ledger
from pipeline.config_produccion import ConfigProduccion, leer_config
from pipeline.drift import tabla_drift
from pipeline.estrategias import cargar_estrategia, cortar, describir
from pipeline.madurar import metricas_y_curvas
from pipeline.reparar import reparar
from pipeline.reporte import generar_reporte
from pipeline.reporte_actual import generar_reporte as generar_reporte_actual
from pipeline.reporte_datos import tablas_del_reporte
from pipeline.reporte_metricas import corte_legible
from pipeline.validar import leer_entrada, validar_entrada

MES_REFERENCIA_DRIFT = 201912  # el último mes de la historia sembrada (2019)
# Hilos de DuckDB para el FE: los 8 vCPU del job de la nube (ADR 0020). Más hilos NO es más rápido:
# las ventanas de 1.514 columnas piden mucha más memoria y se pelean por ella. Medido con 202006 en
# una notebook de 22 hilos: 1.095 s con 22, 248 s con 8.
HILOS_FE = min(8, os.cpu_count() or 1)


# --- I/O de tablas en los almacenes ------------------------------------------

def _leer_parquet(almacen: Almacen, rel: str) -> pd.DataFrame:
    return pd.read_parquet(io.BytesIO(almacen.leer_bytes(rel)))


def _escribir_parquet(almacen: Almacen, rel: str, df: pd.DataFrame) -> None:
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    almacen.escribir_bytes(rel, buf.getvalue())


def _leer_todo(almacen: Almacen, prefijo: str) -> pd.DataFrame:
    """Concatena todos los parquet de un prefijo (o un DataFrame vacío)."""
    partes = [_leer_parquet(almacen, r) for r in almacen.listar(prefijo) if r.endswith(".parquet")]
    return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()


def _historia(mes: int, tipo: str = "reparado") -> str:
    return f"historia/{tipo}/foto_mes={mes}/data.parquet"


# --- Pasos -------------------------------------------------------------------
# Cada paso recibe el contexto (un dict) y le agrega lo que producen los pasos siguientes.

def _validar_entrada(ctx):
    m, al = ctx["mes"], ctx["al"]
    ruta = al.entrada.bajar(ctx["objeto"], ctx["trabajo"] / "entrada.csv")
    ultimo = ledger.ultimo_ok(al.datos, antes_de=m)
    ctx["entrada"] = validar_entrada(leer_entrada(ruta), m, ultimo)


def _reparar(ctx):
    m, al = ctx["mes"], ctx["al"]
    esquema = json.loads(al.datos.leer_bytes("historia/esquema.json"))
    ctx["previo"] = _leer_parquet(al.datos, _historia(sumar_meses(m, -1)))
    ctx["reparado"], ctx["registro"] = reparar(ctx["entrada"], esquema, ctx["previo"])
    al.datos.escribir_bytes(f"reparaciones/{m}.json", json.dumps(ctx["registro"]).encode())


def _agregar_historia(ctx):
    m, al = ctx["mes"], ctx["al"]
    _escribir_parquet(al.datos, _historia(m, "crudo"), ctx["entrada"])  # tal como llegó, para auditar
    _escribir_parquet(al.datos, _historia(m), ctx["reparado"])          # lo que lee el FE


def _reconstruir_clase(ctx):
    """Con el mes m ya se sabe BAJA_1 de m−1 y la clase completa de m−2.

    El "último mes conocido" es el último de la historia, no m: si se reprocesa un mes del
    medio (202003 con 202006 ya procesado), la clase de 202001–202003 se calcula con todo lo
    que hay, y no vuelve atrás a "solo BAJA_1" (eso borraba resultados del reporte).
    """
    m, al = ctx["mes"], ctx["al"]
    ultimo = max(int(r.split("foto_mes=")[1][:6]) for r in al.datos.listar("historia/reparado/"))
    a_leer = [x for x in (sumar_meses(m, k) for k in range(-2, 3)) if x <= ultimo]
    claves = pd.concat([_leer_parquet(al.datos, _historia(x))[[config.ID, config.MES]] for x in a_leer])
    clase = clase_ternaria(claves, ultimo_mes=ultimo)
    for x in (sumar_meses(m, -2), sumar_meses(m, -1), m):
        _escribir_parquet(al.datos, _historia(x, "clase"), clase[clase[config.MES] == x])


def _meses_hasta(m: int) -> list[int]:
    """Todos los meses de la historia, de 201901 a m inclusive."""
    meses, x = [], PRIMER_MES
    while x <= m:
        meses.append(x)
        x = sumar_meses(x, 1)
    return meses


def _fe_por_estrategia(ctx) -> dict[str, str]:
    """El FE de cada estrategia, leído de los manifiestos de sus modelos (sin bajar los modelos).

    Una estrategia que mezcla modelos de FE distintos no tiene un único juego de features para
    puntuar: el mes falla (ADR 0023)."""
    if "fe" not in ctx:
        al, cfg = ctx["al"], ctx["cfg"]
        manifiestos = {ref: leer_manifiesto(al.modelos, ref) for e in cfg.estrategias.values() for ref in e.modelos}
        ctx["manifiestos"], ctx["fe"] = manifiestos, {}
        for e in cfg.estrategias.values():
            fes = {manifiestos[ref].fe_version for ref in e.modelos}
            if len(fes) != 1:
                raise ValueError(f"{e.id}: mezcla modelos de FE distintos {sorted(fes)}")
            ctx["fe"][e.id] = fes.pop()
    return ctx["fe"]


def _historia_imputada(huella: str, mes: int) -> str:
    """Un mes imputado. La carpeta lleva la huella del imputador: uno nuevo no lee meses de otro."""
    return f"historia/imputado/{huella[:16]}/foto_mes={mes}/data.parquet"


def _imputar(ctx):
    """Para los FE que lo necesitan (hoy, Bayesian Ridge): imputa el mes m y lo guarda, y completa
    los meses de 201901 a m−1 que todavía no estén imputados con este imputador (la primera vez).

    El imputador es fijo y trabaja fila por fila, así que imputar cada mes una vez y guardarlo da
    lo mismo que imputar toda la historia en cada corrida (ADR 0023). El mes m se imputa siempre:
    si se reprocesa con un archivo corregido, su versión reparada cambió."""
    m, al, trabajo = ctx["mes"], ctx["al"], ctx["trabajo"]
    ctx["imputado"] = {}
    for fe_version in sorted(set(_fe_por_estrategia(ctx).values())):
        archivo = FES[fe_version]
        if archivo is None:
            continue
        # Todos los modelos activos de este FE tienen que traer el mismo imputador.
        refs = sorted(ref for ref, man in ctx["manifiestos"].items() if man.fe_version == fe_version)
        huellas = {ctx["manifiestos"][ref].archivos[archivo] for ref in refs}
        if len(huellas) != 1:
            raise ValueError(f"{fe_version}: los modelos {refs} traen imputadores distintos")
        huella = huellas.pop()
        ruta = bajar_archivo(al.modelos, refs[0], ctx["manifiestos"][refs[0]], archivo, trabajo / "modelos")
        art = features_br.cargar_imputador(ruta)  # recién después de verificar el sha256
        rutas = []
        for x in _meses_hasta(m):
            rel = _historia_imputada(huella, x)
            if x == m or not al.datos.existe(rel):
                con = duckdb.connect()
                try:
                    reparado = al.datos.bajar(_historia(x), trabajo / "reparado" / f"{x}.parquet")
                    con.execute(f"CREATE VIEW mes AS SELECT * FROM read_parquet('{reparado.as_posix()}')")
                    _escribir_parquet(al.datos, rel, features_br.imputar_mes(con, "mes", x, art))
                finally:
                    con.close()
            rutas.append(al.datos.bajar(rel, trabajo / "imputado" / fe_version / f"{x}.parquet"))
        ctx["imputado"][fe_version] = rutas


def _features(ctx):
    """Calcula, para el mes m, cada FE que usan las estrategias activas (ADR 0023).

    - equipo-v2: sobre la historia reparada de 201901 a m (nunca meses posteriores: si se
      reprocesa un mes del medio, no puede ver el futuro). Los hist_* usan toda la historia del
      cliente (ADR 0019), por eso no alcanza con m−2 y m−1.
    - bayesian-ridge-v4: lo mismo, sobre la historia imputada que dejó el paso `imputar`.
    """
    m, al, trabajo = ctx["mes"], ctx["al"], ctx["trabajo"]
    ctx["features"] = {}
    for fe_version in sorted(set(_fe_por_estrategia(ctx).values())):
        if fe_version == FE_VERSION:
            rutas = [al.datos.bajar(_historia(x), trabajo / "historia" / f"{x}.parquet") for x in _meses_hasta(m)]
            calcular = calcular_features
        else:
            rutas, calcular = ctx["imputado"][fe_version], features_br.calcular_features_br
        con = duckdb.connect()
        try:
            con.execute("SET enable_progress_bar = false")
            con.execute(f"SET threads = {HILOS_FE}")
            lista = ", ".join(f"'{r.as_posix()}'" for r in rutas)
            # union_by_name: un mismo tipo puede llegar como int en un mes y float en otro (nulos)
            con.execute(f"CREATE VIEW historia AS SELECT * FROM read_parquet([{lista}], union_by_name=true)")
            ctx["features"][fe_version] = calcular(con, "historia", [m])
        finally:
            con.close()
        # Huella de cada columna: compara corridas y máquinas columna por columna (T3: la nube y
        # la M4 dieron salidas distintas y hay que saber en qué features). Una por FE.
        huellas = {"fe_version": fe_version, "columnas": huellas_columnas(ctx["features"][fe_version])}
        al.datos.escribir_bytes(f"metricas/huellas_fe/foto_mes={m}/{fe_version}.json", json.dumps(huellas).encode())


def _drift(ctx):
    m, al = ctx["mes"], ctx["al"]
    actual = ctx["reparado"]
    columnas = [c for c in actual.columns if c not in (config.ID, config.MES)]
    referencias = {str(MES_REFERENCIA_DRIFT): _leer_parquet(al.datos, _historia(MES_REFERENCIA_DRIFT)),
                   "mes_anterior": ctx["previo"]}
    partes = [tabla_drift(ref, actual, columnas).assign(foto_mes=m, contra=contra)
              for contra, ref in referencias.items()]
    # nulos_*: el reporte los usa para separar un dato roto (variable vacía) del drift real
    drift = pd.concat(partes, ignore_index=True)[
        ["foto_mes", "contra", "variable", "psi", "nulos_ref", "nulos_actual"]]
    _escribir_parquet(al.datos, f"metricas/drift/foto_mes={m}/data.parquet", drift)


def _puntuar(ctx):
    m, al, cfg = ctx["mes"], ctx["al"], ctx["cfg"]
    cargados, puntuadas, ctx["scores"] = {}, {}, {}
    for e in cfg.estrategias.values():
        features = ctx["features"][_fe_por_estrategia(ctx)[e.id]]  # las del FE de sus modelos
        for ref in e.modelos:
            if ref not in cargados:  # dos estrategias con el mismo modelo lo bajan una sola vez
                cargados[ref] = cargar_modelo(al.modelos, ref, ctx["trabajo"] / "modelos")
        # Dos estrategias que solo difieren en el corte (ADR 0025) dan la misma probabilidad:
        # se puntúa una vez. Puntuar los 9 modelos es lo más caro después de las features.
        clave = (e.modulo, tuple(e.modelos), repr(sorted(e.params.items())))
        if clave not in puntuadas:
            puntuadas[clave] = cargar_estrategia(e.modulo).puntuar(
                features, {ref: cargados[ref] for ref in e.modelos}, e.params)
        probabilidad = puntuadas[clave]
        ctx["scores"][e.id] = pd.DataFrame({
            config.ID: features[config.ID].to_numpy(), "probabilidad": probabilidad,
            "enviar": cortar(probabilidad, e.corte)})
    for id_, s in ctx["scores"].items():
        _escribir_parquet(al.datos, f"scores/foto_mes={m}/estrategia={id_}/data.parquet", s)


def _elegir(ctx):
    m, al, cfg = ctx["mes"], ctx["al"], ctx["cfg"]
    salida = ctx["scores"][cfg.campeona].copy()
    salida["estrategia"] = cfg.campeona
    salida["ranking"] = salida["probabilidad"].rank(ascending=False, method="first").astype(int)
    al.salidas.escribir_bytes(f"output/churn_{m}.csv", salida.to_csv(index=False).encode())


def _todos_los_scores(al: Almacenes) -> pd.DataFrame:
    partes = []
    for rel in al.datos.listar("scores/"):
        mes = int(rel.split("foto_mes=")[1][:6])
        estrategia = rel.split("estrategia=")[1].split("/")[0]
        partes.append(_leer_parquet(al.datos, rel).assign(foto_mes=mes, estrategia=estrategia))
    return pd.concat(partes, ignore_index=True)


def _madurar(ctx):
    al = ctx["al"]
    ctx["todos_scores"] = _todos_los_scores(al)
    clase = _leer_todo(al.datos, "historia/clase/")
    maduras, curvas = metricas_y_curvas(ctx["todos_scores"], clase)
    _escribir_parquet(al.datos, "metricas/maduras.parquet", maduras)
    _escribir_parquet(al.datos, "metricas/curvas.parquet", curvas)


def _tabla_corridas(al: Almacenes, actual: dict) -> pd.DataFrame:
    """La última corrida de cada mes (si se reprocesó, manda la última) + la que está corriendo."""
    ultimas = {}
    for rel in al.datos.listar("corridas/"):
        c = json.loads(al.datos.leer_bytes(rel))
        ultimas[c["mes"]] = c  # listar viene ordenado: el timestamp más nuevo queda último
    ultimas[actual["mes"]] = actual
    filas = [(mes, paso, s) for mes, c in sorted(ultimas.items())
             for paso, s in (c["segundos"] | {"total": c["total"]}).items()]
    return pd.DataFrame(filas, columns=["foto_mes", "paso", "segundos"])


def _tabla_scores(scores: pd.DataFrame) -> pd.DataFrame:
    g = scores.groupby(["foto_mes", "estrategia"])
    resumen = g["probabilidad"].quantile([0.5, 0.9, 0.99]).unstack()
    resumen.columns = ["p50", "p90", "p99"]
    return resumen.join(g["enviar"].sum().rename("envios")).join(g.size().rename("clientes")).reset_index()


def _tabla_solapamiento(scores: pd.DataFrame) -> pd.DataFrame:
    filas = []
    for mes, s in scores.groupby("foto_mes"):
        enviados = {e: set(g.loc[g["enviar"] == 1, config.ID]) for e, g in s.groupby("estrategia")}
        for a, b in combinations(sorted(enviados), 2):
            union = enviados[a] | enviados[b]
            filas.append((mes, a, b, len(enviados[a] & enviados[b]) / len(union) if union else 1.0))
    return pd.DataFrame(filas, columns=["foto_mes", "estrategia_a", "estrategia_b", "jaccard_top"])


def _tabla_reparaciones(al: Almacenes) -> pd.DataFrame:
    filas = [{"foto_mes": int(rel.split("/")[-1][:6])} | r
             for rel in al.datos.listar("reparaciones/") for r in json.loads(al.datos.leer_bytes(rel))]
    columnas = ["foto_mes", "columna", "tipo", "detalle", "regla"]
    return pd.DataFrame(filas)[columnas] if filas else pd.DataFrame(columns=columnas)


def _tabla_estrategias(cfg: ConfigProduccion) -> pd.DataFrame:
    """Lo que dice produccion.yaml: cuál define la salida y con qué puntúa y corta cada una."""
    return pd.DataFrame([{
        "estrategia": e.id, "campeona": e.id == cfg.campeona, "modulo": e.modulo,
        "modelos": ", ".join(e.modelos),
        "parametros": ", ".join(f"{k}: {v}" for k, v in e.params.items()) or "—",
        "corte": describir(e.corte)} for e in cfg.estrategias.values()])


def _avisos(cfg: ConfigProduccion) -> list[str]:
    """Decisiones pendientes que el reporte tiene que mostrar (un corte marcado `provisorio`)."""
    return [f"Corte PROVISORIO en {e.id} ({corte_legible(describir(e.corte))}): falta decidir a cuántos clientes se "
            f"les envía. Se decide con los meses de 2019, sin mirar los resultados de 2020." for e in cfg.estrategias.values()
            if e.corte.get("provisorio")]


def _subir_reporte(al: Almacenes, carpeta: Path, destino: str) -> None:
    for archivo in sorted(carpeta.iterdir()):
        al.salidas.subir(archivo, f"{destino}{archivo.name}")


def _reporte(ctx):
    """Arma las dos versiones del reporte con los mismos datos, hasta que el equipo elija una (ADR 0027):
    la actual en reporte/ y la nueva en reporte/nueva/."""
    al = ctx["al"]
    actual = {"mes": ctx["mes"], "segundos": dict(ctx["segundos"]), "total": _total(ctx)["total"]}
    tablas = {"corridas": _tabla_corridas(al, actual),
              "reparaciones": _tabla_reparaciones(al),
              "drift": _leer_todo(al.datos, "metricas/drift/"),
              "scores": _tabla_scores(ctx["todos_scores"]),
              "solapamiento": _tabla_solapamiento(ctx["todos_scores"]),
              "maduras": _leer_parquet(al.datos, "metricas/maduras.parquet"),
              "curvas": _leer_parquet(al.datos, "metricas/curvas.parquet"),
              "estrategias": _tabla_estrategias(ctx["cfg"])}
    tiempo, avisos = ctx["cfg"].tiempo, _avisos(ctx["cfg"])
    _subir_reporte(al, generar_reporte_actual(tablas, ctx["trabajo"] / "reporte_actual", tiempo, avisos).parent, "reporte/")
    try:
        tablas |= tablas_del_reporte(al, ctx["cfg"], ctx["mes"], ctx["trabajo"], ctx["todos_scores"], tablas["maduras"],
                                     tablas["reparaciones"])
        _subir_reporte(al, generar_reporte(tablas, ctx["trabajo"] / "reporte", tiempo, avisos).parent, "reporte/nueva/")
    except Exception as e:  # está a prueba: si falla, el mes cierra igual con el reporte actual
        print(f"reporte: no se pudo armar la versión nueva: {e!r}", flush=True)


PASOS = [("validar_entrada", _validar_entrada), ("reparar", _reparar),
         ("agregar_historia", _agregar_historia), ("reconstruir_clase", _reconstruir_clase),
         ("imputar", _imputar), ("features", _features), ("drift", _drift), ("puntuar", _puntuar), ("elegir", _elegir),
         ("madurar", _madurar), ("reporte", _reporte)]


def _total(ctx) -> dict:
    """Tiempos del mes. `total` es lo que cuenta contra el presupuesto de produccion.yaml (ADR 0018).

    - espera: de la subida del archivo al arranque del job (evento + cola + arranque).
    - job: del arranque del job a ahora.
    - total: espera + job si el job lo lanzó la subida (`desde_evento`: el workflow pasa --evento);
      solo job si no (reprocesar un mes un día después marcaría 86.400 s). Antes se adivinaba con
      un umbral de 120 s de espera, pero en Cloud Run la espera real llegó a 144 s (T3).
    """
    ahora = datetime.now(timezone.utc)
    espera = (ctx["inicio_job"] - ctx["subido"]).total_seconds()
    job = (ahora - ctx["inicio_job"]).total_seconds()
    total = job + espera if ctx["desde_evento"] else job
    return {"total": round(total, 1), "espera": round(espera, 1), "job": round(job, 1)}


def puntuar_retroactivo(mes: int, al: Almacenes, cfg: ConfigProduccion, trabajo: Path) -> None:
    """Puntúa un mes de 2019 que los modelos no vieron (201911 y 201912, ADR 0022).

    Son los mismos pasos `imputar`, `features` y `puntuar` de producción. No pasa por el ledger ni escribe
    `output/`: no hubo campaña, solo hace falta el score para medir su ganancia cuando llegue m+2.
    """
    if mes not in MESES_DASHBOARD:
        raise ValueError(f"{mes}: retroactivo es solo para {MESES_DASHBOARD}; los anteriores se usaron para entrenar")
    ctx = {"mes": mes, "al": al, "cfg": cfg, "trabajo": Path(trabajo) / str(mes)}
    ctx["trabajo"].mkdir(parents=True, exist_ok=True)
    _imputar(ctx)  # si alguna estrategia usa Bayesian Ridge (ADR 0023); si no, no hace nada
    _features(ctx)
    _puntuar(ctx)


def procesar_mes(mes: int, al: Almacenes, cfg: ConfigProduccion, trabajo: Path,
                 desde_evento: bool = False) -> dict:
    """Procesa un mes de punta a punta. `desde_evento`: lo disparó la subida del archivo (el
    workflow o la simulación local), así que la espera desde la subida cuenta para el total."""
    objeto = f"input/{mes}.csv"
    if not al.entrada.existe(objeto):
        raise FileNotFoundError(f"no está {objeto} en {al.entrada.raiz}")
    inicio_job = datetime.now(timezone.utc)
    if not ledger.reclamar(al.datos, mes, objeto):
        # Ya hay registro: ok (no se hace nada) o quedó colgado/fallido de antes. Se informa el
        # estado real para que el operador sepa si tiene que reprocesar.
        registro = ledger.leer(al.datos, mes)
        estado = "ya_procesado" if registro["estado"] == "ok" else registro["estado"]
        consejo = "" if estado == "ya_procesado" else f" (si no avanza: make reprocesar MES={mes})"
        print(f"[{mes}] ledger en estado {registro['estado']} desde {registro.get('inicio')}: "
              f"no se hace nada{consejo}", flush=True)
        return {"estado": estado}
    ctx = {"mes": mes, "al": al, "cfg": cfg, "objeto": objeto, "trabajo": Path(trabajo) / str(mes),
           "subido": al.entrada.creado(objeto), "inicio_job": inicio_job, "segundos": {},
           "desde_evento": desde_evento}
    ctx["trabajo"].mkdir(parents=True, exist_ok=True)
    paso = "inicio"
    try:
        for paso, funcion in PASOS:
            t0 = time.perf_counter()
            funcion(ctx)
            ctx["segundos"][paso] = round(time.perf_counter() - t0, 2)
            print(f"[{mes}] {paso} {ctx['segundos'][paso]}s", flush=True)
    except BaseException as e:  # también Ctrl-C: un mes nunca queda en_curso por una falla de Python
        ledger.marcar(al.datos, mes, "fallido", paso=paso, error=repr(e), segundos=ctx["segundos"])
        print(f"[{mes}] FALLÓ en {paso}: {e!r}", flush=True)
        raise
    tiempos = _total(ctx)
    total = tiempos["total"]
    corrida = {"mes": mes, "segundos": ctx["segundos"]} | tiempos
    sello = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    al.datos.escribir_bytes(f"corridas/{mes}/{sello}.json", json.dumps(corrida).encode())
    ledger.marcar(al.datos, mes, "ok", segundos=ctx["segundos"], **tiempos)
    print(f"[{mes}] ok en {total}s (espera {tiempos['espera']}s, job {tiempos['job']}s)", flush=True)
    return {"estado": "ok", "segundos": ctx["segundos"]} | tiempos


def main(argv: list[str] | None = None) -> int:
    """`python -m pipeline.produccion <yyyymm> [--evento]`. El workflow despachar-mes pasa --evento;
    reprocesar (gcloud run jobs execute) y las corridas a mano, no."""
    argv = sys.argv[1:] if argv is None else argv
    try:
        mes = verificar_mes_produccion(int(argv[0]))
        if argv[1:] not in ([], ["--evento"]):
            raise ValueError(f"argumentos de más: {argv[1:]}")
    except (IndexError, ValueError) as e:
        print(f"uso: python -m pipeline.produccion <yyyymm> [--evento] (≥ 202001): {e}", flush=True)
        return 2
    try:
        with tempfile.TemporaryDirectory() as trabajo:
            procesar_mes(mes, almacenes_desde_entorno(), leer_config(), Path(trabajo),
                         desde_evento=argv[1:] == ["--evento"])
    except Exception:
        traceback.print_exc()  # en Cloud Run el log es lo único que queda: siempre con el stack
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
