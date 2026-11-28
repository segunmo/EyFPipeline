"""El orquestador del mes: `python -m pipeline.produccion <yyyymm>` (ADR 0007).

Corre en orden, cada paso cronometrado y con una línea de log:

  reclamar → validar_entrada → reparar → agregar_historia → reconstruir_clase → features →
  drift → puntuar → elegir → madurar → reporte → cerrar

- reclamar: el ledger garantiza que el mes se procese una sola vez (ADR 0004).
- Si un paso falla, el ledger queda `fallido` con el paso y el error, y el job sale con 1.
  La salida (`output/churn_<m>.csv`) se escribe recién después de puntuar todas las estrategias.
- Todo se lee y escribe a través de los almacenes (carpetas locales o gs://, ADR 0016):
  DuckDB y LightGBM trabajan sobre copias en un directorio temporal.

Corre igual en la notebook (carpetas bajo work/local) y en Cloud Run (variables EYF_*).
"""
import io
import json
import sys
import tempfile
import time
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

import duckdb
import pandas as pd

from comun import config
from comun.almacen import Almacen, Almacenes, almacenes_desde_entorno
from comun.catalogo import cargar_modelo
from comun.clase import clase_ternaria
from comun.features import calcular_features
from comun.meses import sumar_meses, verificar_mes_produccion
from pipeline import ledger
from pipeline.config_produccion import ConfigProduccion, leer_config
from pipeline.drift import tabla_drift
from pipeline.estrategias import cargar_estrategia, cortar
from pipeline.madurar import metricas_maduras
from pipeline.reparar import reparar
from pipeline.reporte import generar_reporte
from pipeline.validar import leer_entrada, validar_entrada

MES_REFERENCIA_DRIFT = 201912  # el último mes de la historia sembrada (2019)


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
    """Con el mes m ya se sabe BAJA_1 de m−1 y la clase completa de m−2."""
    m, al = ctx["mes"], ctx["al"]
    meses = [sumar_meses(m, -2), sumar_meses(m, -1), m]
    claves = pd.concat([_leer_parquet(al.datos, _historia(x))[[config.ID, config.MES]] for x in meses])
    clase = clase_ternaria(claves, ultimo_mes=m)
    for x in meses:
        _escribir_parquet(al.datos, _historia(x, "clase"), clase[clase[config.MES] == x])


def _features(ctx):
    m, al, trabajo = ctx["mes"], ctx["al"], ctx["trabajo"]
    rutas = [al.datos.bajar(_historia(x), trabajo / "historia" / f"{x}.parquet")
             for x in (sumar_meses(m, -2), sumar_meses(m, -1), m)]
    con = duckdb.connect()
    try:
        con.execute("SET enable_progress_bar = false")
        lista = ", ".join(f"'{r.as_posix()}'" for r in rutas)
        # union_by_name: un mismo tipo puede llegar como int en un mes y float en otro (nulos)
        con.execute(f"CREATE VIEW historia AS SELECT * FROM read_parquet([{lista}], union_by_name=true)")
        ctx["features"] = calcular_features(con, "historia", [m])
    finally:
        con.close()


def _drift(ctx):
    m, al = ctx["mes"], ctx["al"]
    actual = ctx["reparado"]
    columnas = [c for c in actual.columns if c not in (config.ID, config.MES)]
    referencias = {str(MES_REFERENCIA_DRIFT): _leer_parquet(al.datos, _historia(MES_REFERENCIA_DRIFT)),
                   "mes_anterior": ctx["previo"]}
    partes = [tabla_drift(ref, actual, columnas).assign(foto_mes=m, contra=contra)
              for contra, ref in referencias.items()]
    drift = pd.concat(partes, ignore_index=True)[["foto_mes", "contra", "variable", "psi"]]
    _escribir_parquet(al.datos, f"metricas/drift/foto_mes={m}/data.parquet", drift)


def _puntuar(ctx):
    m, al, cfg = ctx["mes"], ctx["al"], ctx["cfg"]
    features = ctx["features"]
    cargados, ctx["scores"] = {}, {}
    for e in cfg.estrategias.values():
        for ref in e.modelos:
            if ref not in cargados:  # dos estrategias con el mismo modelo lo bajan una sola vez
                cargados[ref] = cargar_modelo(al.modelos, ref, ctx["trabajo"] / "modelos")
        probabilidad = cargar_estrategia(e.modulo).puntuar(
            features, {ref: cargados[ref] for ref in e.modelos}, e.params)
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
    _escribir_parquet(al.datos, "metricas/maduras.parquet", metricas_maduras(ctx["todos_scores"], clase))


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
    return resumen.join(g["enviar"].sum().rename("envios")).reset_index()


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
    columnas = ["foto_mes", "columna", "tipo", "regla"]
    return pd.DataFrame(filas)[columnas] if filas else pd.DataFrame(columns=columnas)


def _reporte(ctx):
    al = ctx["al"]
    actual = {"mes": ctx["mes"], "segundos": dict(ctx["segundos"]), "total": _total(ctx)}
    tablas = {"corridas": _tabla_corridas(al, actual),
              "reparaciones": _tabla_reparaciones(al),
              "drift": _leer_todo(al.datos, "metricas/drift/"),
              "scores": _tabla_scores(ctx["todos_scores"]),
              "solapamiento": _tabla_solapamiento(ctx["todos_scores"]),
              "maduras": _leer_parquet(al.datos, "metricas/maduras.parquet")}
    destino = generar_reporte(tablas, ctx["trabajo"] / "reporte").parent
    for archivo in sorted(destino.iterdir()):
        al.salidas.subir(archivo, f"reporte/{archivo.name}")


PASOS = [("validar_entrada", _validar_entrada), ("reparar", _reparar),
         ("agregar_historia", _agregar_historia), ("reconstruir_clase", _reconstruir_clase),
         ("features", _features), ("drift", _drift), ("puntuar", _puntuar), ("elegir", _elegir),
         ("madurar", _madurar), ("reporte", _reporte)]


def _total(ctx) -> float:
    """Segundos desde que se subió el archivo (lo que cuenta para el límite de 5 min)."""
    return round((datetime.now(timezone.utc) - ctx["subido"]).total_seconds(), 1)


def procesar_mes(mes: int, al: Almacenes, cfg: ConfigProduccion, trabajo: Path) -> dict:
    objeto = f"input/{mes}.csv"
    if not al.entrada.existe(objeto):
        raise FileNotFoundError(f"no está {objeto} en {al.entrada.raiz}")
    if not ledger.reclamar(al.datos, mes, objeto):
        print(f"[{mes}] ya procesado (o en curso): no se hace nada", flush=True)
        return {"estado": "ya_procesado"}
    ctx = {"mes": mes, "al": al, "cfg": cfg, "objeto": objeto, "trabajo": Path(trabajo) / str(mes),
           "subido": al.entrada.creado(objeto), "segundos": {}}
    ctx["trabajo"].mkdir(parents=True, exist_ok=True)
    paso = "inicio"
    try:
        for paso, funcion in PASOS:
            t0 = time.perf_counter()
            funcion(ctx)
            ctx["segundos"][paso] = round(time.perf_counter() - t0, 2)
            print(f"[{mes}] {paso} {ctx['segundos'][paso]}s", flush=True)
    except Exception as e:
        ledger.marcar(al.datos, mes, "fallido", paso=paso, error=repr(e), segundos=ctx["segundos"])
        print(f"[{mes}] FALLÓ en {paso}: {e!r}", flush=True)
        raise
    total = _total(ctx)
    corrida = {"mes": mes, "segundos": ctx["segundos"], "total": total}
    sello = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    al.datos.escribir_bytes(f"corridas/{mes}/{sello}.json", json.dumps(corrida).encode())
    ledger.marcar(al.datos, mes, "ok", total=total, segundos=ctx["segundos"])
    print(f"[{mes}] ok en {total}s desde la subida", flush=True)
    return {"estado": "ok", "segundos": ctx["segundos"], "total": total}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        mes = verificar_mes_produccion(int(argv[0]))
    except (IndexError, ValueError) as e:
        print(f"uso: python -m pipeline.produccion <yyyymm> (≥ 202001): {e}", flush=True)
        return 2
    try:
        with tempfile.TemporaryDirectory() as trabajo:
            procesar_mes(mes, almacenes_desde_entorno(), leer_config(), Path(trabajo))
    except Exception:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
