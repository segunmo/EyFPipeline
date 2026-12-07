"""Comandos de operación del pipeline: `python -m pipeline.operar <comando>`.

  simular --desde 202001 --hasta 202006 [--origen work/simulacion/input]
      Sube los CSV de a uno a input/ y procesa cada mes (en local, en un proceso nuevo por mes).
  reset [--si]
      Vuelve los datos al estado de la siembra: borra todo lo de 2020 en adelante (historia,
      scores, métricas, ledger, corridas, salidas, input/). No toca 2019 ni los modelos.
  retroactivo
      Puntúa 201911 y 201912 con las estrategias de hoy, para que al cargar 202001 ya se mida la
      ganancia de 201911 (ADR 0022). Se corre una vez, antes de simular y después de cada reset.
  reprocesar --mes M
      Libera el ledger del mes y lo vuelve a procesar. Es una decisión manual (ADR 0004).
  estado
      Una línea por mes: estado del ledger, tiempo total y, si falló, en qué paso.

Los almacenes salen de las variables EYF_* (o de work/local). Si apuntan a gs:// (modo nube),
simular solo SUBE el archivo y espera el ledger: el evento del bucket dispara el job en Cloud
Run (ADR 0001). reprocesar lanza el job con gcloud (necesita EYF_JOB y EYF_REGION; el Makefile
las pone desde terraform output).
"""
import argparse
import io
import json
import os
import subprocess
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import pandas as pd

from comun import config
from comun.almacen import Almacenes, almacenes_desde_entorno
from comun.clase import clase_ternaria
from comun.meses import MESES_DASHBOARD, sumar_meses, verificar_mes_produccion
from pipeline import ledger
from pipeline.config_produccion import leer_config
from pipeline.produccion import procesar_mes, puntuar_retroactivo
from pipeline.sembrar import SIMULADOS_DEFAULT

PRIMER_MES_PRODUCCION = 202001


def _es_nube(al: Almacenes) -> bool:
    return any(a.raiz.startswith("gs://") for a in (al.entrada, al.datos, al.salidas))


ESPERA_MAXIMA = 1800  # el timeout del job en Cloud Run (infra/terraform/main/job.tf)


def esperar_ledger(datos, mes: int, intervalo: float = 10, limite: float = ESPERA_MAXIMA) -> str:
    """Espera a que el ledger del mes salga de en_curso. Devuelve ok | fallido | en_curso |
    sin_registro (si se pasó el límite sin terminar)."""
    inicio = time.monotonic()
    while True:
        estado = ledger.leer(datos, mes)["estado"] if datos.existe(f"ledger/{mes}.json") else "sin_registro"
        if estado in ("ok", "fallido") or time.monotonic() - inicio >= limite:
            return estado
        time.sleep(intervalo)


def _en_proceso_nuevo(funcion, *args, **kwargs):
    """Corre la función en un proceso limpio y devuelve su resultado (o levanta su error).

    Cada mes arranca de cero, como el job de la nube. Con los 6 meses en un mismo proceso la
    corrida se degradaba: `puntuar`, que hace siempre el mismo trabajo, pasó de 40 a 217 s.
    """
    with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn")) as proceso:
        return proceso.submit(funcion, *args, **kwargs).result()


def _procesar(al: Almacenes, mes: int, desde_evento: bool = True) -> str:
    """Local: procesa en un proceso nuevo. Nube: el job ya lo disparó la subida; solo se espera el ledger."""
    if _es_nube(al):
        return esperar_ledger(al.datos, mes)
    with tempfile.TemporaryDirectory() as trabajo:
        # Local: la subida de recién hace las veces del evento, así que la espera cuenta (no al
        # reprocesar, que corre mucho después de la subida).
        return _en_proceso_nuevo(procesar_mes, mes, al, leer_config(), Path(trabajo),
                                 desde_evento=desde_evento)["estado"]


def simular(al: Almacenes, desde: int, hasta: int, origen: Path) -> int:
    mes = verificar_mes_produccion(desde)
    while mes <= hasta:
        al.entrada.subir(Path(origen) / f"{mes}.csv", f"input/{mes}.csv")
        resultado = _procesar(al, mes)
        print(f"[{mes}] subido; estado: {resultado}", flush=True)
        if resultado not in ("ok", "ya_procesado"):
            # Seguir con m+1 fallaría por secuencia y ensuciaría otro mes: se frena acá.
            print(f"[{mes}] frenado: el mes no está ok. Mirá `make estado` y, si corresponde, "
                  f"`make reprocesar MES={mes}`", flush=True)
            return 1
        mes = sumar_meses(mes, 1)
    return 0


def retroactivo(al: Almacenes) -> int:
    for mes in MESES_DASHBOARD:
        inicio = time.monotonic()
        with tempfile.TemporaryDirectory() as trabajo:
            if _es_nube(al):
                # En la nube corre dentro del job de Cloud Run (ADR 0024), que ya es un proceso
                # nuevo. Y no se puede pasar a otro proceso: los almacenes gs:// llevan un cliente
                # de GCS que no se serializa (falló así en la primera prueba en la nube).
                puntuar_retroactivo(mes, al, leer_config(), Path(trabajo))
            else:
                _en_proceso_nuevo(puntuar_retroactivo, mes, al, leer_config(), Path(trabajo))
        print(f"[{mes}] puntuado (retroactivo) en {time.monotonic() - inicio:.0f}s", flush=True)
    return 0


def _mes_de(rel: str) -> int:
    return int(rel.split("foto_mes=")[1][:6])


def reset(al: Almacenes) -> int:
    borrados = 0
    # imputado: los meses de 2020 de la historia imputada (ADR 0023); los de 2019 se conservan.
    for tipo in ("crudo", "reparado", "clase", "imputado"):
        for rel in al.datos.listar(f"historia/{tipo}/"):
            if _mes_de(rel) >= PRIMER_MES_PRODUCCION:
                al.datos.borrar(rel)
                borrados += 1
    for prefijo in ("scores/", "metricas/", "ledger/", "corridas/", "reparaciones/"):
        borrados += al.datos.borrar_prefijo(prefijo)
    borrados += al.salidas.borrar_prefijo("output/") + al.salidas.borrar_prefijo("reporte/")
    borrados += al.entrada.borrar_prefijo("input/")
    # Procesar 2020 completó la clase de 201911 y 201912: se vuelve a la de la siembra
    # (ultimo_mes = 201912 → 201911 solo BAJA_1, 201912 sin clase).
    meses = (201911, 201912)
    claves = pd.concat([pd.read_parquet(io.BytesIO(al.datos.leer_bytes(
        f"historia/reparado/foto_mes={m}/data.parquet")))[[config.ID, config.MES]] for m in meses])
    clase = clase_ternaria(claves, ultimo_mes=meses[-1])
    for m in meses:
        buf = io.BytesIO()
        clase[clase[config.MES] == m].to_parquet(buf, index=False)
        al.datos.escribir_bytes(f"historia/clase/foto_mes={m}/data.parquet", buf.getvalue())
    print(f"reset: {borrados} archivos borrados; la historia quedó en 2019", flush=True)
    return 0


def reprocesar(al: Almacenes, mes: int) -> int:
    ledger.liberar(al.datos, verificar_mes_produccion(mes))
    if _es_nube(al):
        # No se vuelve a subir el archivo (dispararía un segundo evento): se lanza el job directo.
        comando = ["gcloud", "run", "jobs", "execute", os.environ["EYF_JOB"], "--region",
                   os.environ["EYF_REGION"], f"--args=pipeline.produccion,{mes}", "--wait"]
        print(" ".join(comando), flush=True)
        subprocess.run(comando, check=True)
        print(f"[{mes}] estado: {ledger.leer(al.datos, mes)['estado'] if al.datos.existe(f'ledger/{mes}.json') else 'sin_registro'}")
        return 0
    print(f"[{mes}] ledger liberado; estado: {_procesar(al, mes, desde_evento=False)}", flush=True)
    return 0


def estado(al: Almacenes) -> int:
    filas = [json.loads(al.datos.leer_bytes(r)) for r in al.datos.listar("ledger/")]
    if not filas:
        print("ningún mes procesado todavía (la historia termina en 201912)")
    for r in filas:
        detalle = ""
        if r["estado"] == "fallido":
            detalle = f"falló en {r.get('paso')}: {r.get('error')}"
        elif r["estado"] == "en_curso":
            # Un job muerto (timeout, OOM, kill) no llega a marcar nada: queda en_curso.
            detalle = f"inicio={r.get('inicio')} — si no avanza: make reprocesar MES={r['mes']}"
        print(f"{r['mes']}  {r['estado']:<9} total={r.get('total', '-')}s  {detalle}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="comando", required=True)
    s = sub.add_parser("simular")
    s.add_argument("--desde", type=int, default=202001)
    s.add_argument("--hasta", type=int, default=202006)
    s.add_argument("--origen", type=Path, default=SIMULADOS_DEFAULT)
    r = sub.add_parser("reset")
    r.add_argument("--si", action="store_true", help="no pedir confirmación")
    sub.add_parser("retroactivo")
    rp = sub.add_parser("reprocesar")
    rp.add_argument("--mes", type=int, required=True)
    sub.add_parser("estado")
    args = p.parse_args(argv)
    al = almacenes_desde_entorno()
    if args.comando == "simular":
        return simular(al, args.desde, args.hasta, args.origen)
    if args.comando == "reset":
        if not args.si and input(f"¿Borrar todo lo de 2020 en {al.datos.raiz}? [s/N] ").lower() != "s":
            return 1
        return reset(al)
    if args.comando == "retroactivo":
        return retroactivo(al)
    if args.comando == "reprocesar":
        return reprocesar(al, args.mes)
    return estado(al)


if __name__ == "__main__":
    raise SystemExit(main())
