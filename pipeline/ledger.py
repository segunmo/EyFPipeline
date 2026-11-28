"""Ledger: el registro de "cada archivo se procesa una sola vez" (ADR 0004).

Un archivo `ledger/<yyyymm>.json` por mes en el almacén de datos. El primer paso del job lo
crea con `escribir_si_no_existe`, que es atómico (local: os.link; GCS: ifGenerationMatch=0):
si dos eventos llegan para el mismo archivo, solo uno lo crea y el otro termina sin hacer nada.

Estados: en_curso → ok | fallido. Un fallido NO se reintenta solo: `liberar` (que usa
`operar reprocesar`) borra el registro para que alguien decida volver a correrlo.
"""
import json
from datetime import datetime, timezone
from typing import Literal

from comun.almacen import Almacen

MES_SEMBRADO = 201912  # el último mes de la historia sembrada: "ya procesado" desde el arranque


def _rel(mes: int) -> str:
    return f"ledger/{int(mes)}.json"


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat()


def reclamar(datos: Almacen, mes: int, objeto: str) -> bool:
    """Crea el registro en_curso. False si el mes ya tenía registro (otra corrida lo tomó)."""
    registro = {"mes": int(mes), "estado": "en_curso", "objeto": objeto, "inicio": _ahora()}
    return datos.escribir_si_no_existe(_rel(mes), json.dumps(registro).encode())


def leer(datos: Almacen, mes: int) -> dict:
    return json.loads(datos.leer_bytes(_rel(mes)))


def marcar(datos: Almacen, mes: int, estado: Literal["ok", "fallido"], **extra) -> None:
    """Cierra el registro con su estado y datos extra (tiempos, error, paso)."""
    registro = leer(datos, mes) | {"estado": estado, "fin": _ahora()} | extra
    datos.escribir_bytes(_rel(mes), json.dumps(registro, default=str).encode())


def liberar(datos: Almacen, mes: int) -> None:
    """Borra el registro: el mes se puede volver a procesar (decisión manual)."""
    datos.borrar(_rel(mes))


def meses_ok(datos: Almacen) -> list[int]:
    meses = []
    for rel in datos.listar("ledger/"):
        registro = json.loads(datos.leer_bytes(rel))
        if registro.get("estado") == "ok":
            meses.append(int(registro["mes"]))
    return sorted(meses)


def ultimo_ok(datos: Almacen, antes_de: int | None = None) -> int:
    """El último mes procesado bien (201912 si ninguno).

    Con `antes_de`, el último anterior a ese mes: así reprocesar un mes del medio exige que su
    mes anterior esté procesado, no que sea el último de todos.
    """
    meses = [m for m in meses_ok(datos) if antes_de is None or m < antes_de]
    return max(meses, default=MES_SEMBRADO)
