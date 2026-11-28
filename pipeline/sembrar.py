"""Siembra: arma la historia de 2019 desde el crudo y genera los input/ simulados de 2020.

Se corre una sola vez (y después de un `destruir`). Hace dos cosas separadas a propósito:
1. `sembrar_historia`: 201901–201912 del crudo → historia/crudo, historia/reparado y
   historia/clase en el almacén de datos. Es lo único que el pipeline sabe "de antes".
2. `generar_simulados`: 202001–202006 del crudo → CSV sin clase en una carpeta LOCAL, no en
   input/. Subirlos es un acto aparte, para que procesar un mes sea siempre una decisión.

Los meses de 2020 entran a la historia solo por el camino de input/ (pipeline.produccion).
Las guardas de comun/meses.py hacen cumplir las dos reglas: el código falla si se pide algo
fuera de rango.

Correr: .venv/bin/python -m pipeline.sembrar [--crudo data/...csv.gz] [--simulados work/simulacion/input]
"""
import argparse
import io
import json
import tempfile
from pathlib import Path

import duckdb
import pandas as pd

from comun import config
from comun.almacen import Almacenes, almacenes_desde_entorno
from comun.clase import clase_ternaria
from comun.features import opciones_csv
from comun.meses import verificar_mes_historia, verificar_mes_simulacion

MESES_HISTORIA = list(range(201901, 201913))
MESES_SIMULADOS = list(range(202001, 202007))
SIMULADOS_DEFAULT = config.WORK / "simulacion" / "input"


def esquema_equipo() -> dict[str, str]:
    """columna → tipo DuckDB que vio el FE del equipo, sin la clase (el crudo no la tiene)."""
    esquema = pd.read_csv(config.ESQUEMA_ENTRADA)
    esquema = esquema[esquema["variable"] != config.CLASE]
    return dict(zip(esquema["variable"], esquema["tipo_duckdb"]))


def _meses_de_historia(meses) -> list[int]:
    return [verificar_mes_historia(m) for m in meses]


def _leer_crudo(con, crudo: Path, meses: list[int]) -> None:
    """Carga los `meses` del crudo en la tabla `crudo`, con los tipos del equipo y orden fijo."""
    lista = ", ".join(str(int(m)) for m in meses)  # ints ya validados por las guardas
    con.execute(
        f"CREATE TABLE crudo AS SELECT * FROM read_csv(?, {opciones_csv(esquema_equipo())}) "
        f"WHERE {config.MES} IN ({lista}) ORDER BY {config.MES}, {config.ID}",
        [str(crudo)])


def _parquet_bytes(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    return buf.getvalue()


def sembrar_historia(crudo: Path, al: Almacenes) -> None:
    """2019 del crudo → historia/{crudo,reparado,clase}/foto_mes=<m>/ + historia/esquema.json."""
    meses = _meses_de_historia(MESES_HISTORIA)
    con = duckdb.connect()
    try:
        con.execute("SET enable_progress_bar = false")
        _leer_crudo(con, crudo, meses)
        presentes = [r[0] for r in con.execute(
            f"SELECT DISTINCT {config.MES} FROM crudo ORDER BY 1").fetchall()]
        claves = con.execute(f"SELECT {config.ID}, {config.MES} FROM crudo").df()
        # ultimo_mes = 201912: 201911 solo puede ser BAJA_1 y 201912 queda sin clase, igual que el FE
        clase = clase_ternaria(claves, ultimo_mes=meses[-1])
        for mes in presentes:
            verificar_mes_historia(mes)
            datos = _parquet_bytes(con.execute(
                f"SELECT * FROM crudo WHERE {config.MES} = {int(mes)} "
                f"ORDER BY {config.ID}").df())
            # En 2019 "reparado" es igual al crudo: las correcciones de 2019 viven en el FE (ADR 0009)
            al.datos.escribir_bytes(f"historia/crudo/foto_mes={mes}/data.parquet", datos)
            al.datos.escribir_bytes(f"historia/reparado/foto_mes={mes}/data.parquet", datos)
            al.datos.escribir_bytes(f"historia/clase/foto_mes={mes}/data.parquet",
                                    _parquet_bytes(clase[clase[config.MES] == mes]))
        esquema = {c: t for c, t, *_ in con.execute("DESCRIBE crudo").fetchall()}
    finally:
        con.close()
    # El "esquema esperado" de reparar: lo que un mes nuevo tiene que parecerse a la historia
    al.datos.escribir_bytes("historia/esquema.json", json.dumps(esquema, indent=1).encode())


def generar_simulados(crudo: Path, destino: Path) -> list[Path]:
    """202001–202006 del crudo → destino/<yyyymm>.csv, con encabezado y sin clase."""
    meses = [verificar_mes_simulacion(m) for m in MESES_SIMULADOS]
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    rutas = []
    try:
        con.execute("SET enable_progress_bar = false")
        _leer_crudo(con, crudo, meses)
        for mes in meses:
            ruta = destino / f"{mes}.csv"
            con.execute(f"COPY (SELECT * FROM crudo WHERE {config.MES} = {int(mes)} "
                        f"ORDER BY {config.ID}) TO '{ruta.as_posix()}' (HEADER, DELIMITER ',')")
            rutas.append(ruta)
    finally:
        con.close()
    return rutas


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--crudo", type=Path, default=config.CRUDO)
    p.add_argument("--simulados", type=Path, default=SIMULADOS_DEFAULT)
    args = p.parse_args(argv)
    al = almacenes_desde_entorno()
    sembrar_historia(args.crudo, al)
    print(f"historia 2019 sembrada en {al.datos.raiz}")
    for ruta in generar_simulados(args.crudo, args.simulados):
        print(f"simulado: {ruta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
