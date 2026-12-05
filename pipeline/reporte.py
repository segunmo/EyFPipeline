"""Reporte acumulativo: un index.html autocontenido + un CSV por tabla (ADR 0014).

Se regenera ENTERO en cada corrida desde las tablas guardadas, así es idempotente: procesar
el mismo mes dos veces da el mismo reporte. Lo estético no importa (la consigna dice que un
Excel puede sacar la nota máxima); importa qué informa:
- Operación: ¿cuánto tardó cada mes y cada paso? ¿Cuánto del presupuesto usó? ¿Se pasó del
  margen o del límite (ADR 0018)?
- Datos: ¿qué llegó roto y qué se hizo? ¿Cuánto se movieron las variables (PSI)?
- Scores: ¿cómo se distribuyen? ¿Cuánto coinciden los enviados de cada estrategia?
- Resultados con clase: ganancia real de cada estrategia cuando la clase maduró (m+2).
"""
import base64
import io
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # sin pantalla: corre igual en la nube
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from pipeline.config_produccion import Tiempo  # noqa: E402

SIN_CLASE = "todavía no hay meses con clase completa"


def _png(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=90, bbox_inches="tight")
    plt.close(fig)
    return f'<img src="data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}">'


def _tabla(df: pd.DataFrame, vacia: str = "sin datos") -> str:
    return df.to_html(index=False, float_format=lambda x: f"{x:,.4g}") if len(df) else f"<p>{vacia}</p>"


def _grafico_lineas(df, x, y, serie, titulo, lineas: dict | None = None) -> str:
    """`lineas`: referencias horizontales {etiqueta: valor} (por ejemplo, margen y límite)."""
    fig, ax = plt.subplots(figsize=(7, 3))
    for nombre, g in df.groupby(serie):
        ax.plot(g[x].astype(str), g[y], marker="o", label=str(nombre))
    for (etiqueta, valor), color in zip((lineas or {}).items(), ["orange", "red"]):
        ax.axhline(valor, color=color, linestyle="--", label=f"{etiqueta} ({valor:g})")
    ax.set_title(titulo)
    ax.legend(fontsize=7)
    return _png(fig)


def _mmss(segundos: float) -> str:
    return f"{int(segundos // 60)}:{int(segundos % 60):02d}"


def _alerta(segundos: float, tiempo: Tiempo) -> str:
    """Pasar el límite incumple la consigna; pasar el margen todavía cumple, pero sin aire (ADR 0018)."""
    if segundos > tiempo.limite_s:
        return f"SUPERA {tiempo.limite_s // 60} MIN"
    if segundos > tiempo.margen_s:
        return "SIN MARGEN"
    return ""


def _operacion(corridas: pd.DataFrame, tiempo: Tiempo) -> str:
    totales = corridas[corridas["paso"] == "total"][["foto_mes", "segundos"]].copy()
    # Un mes corto no es un error: se muestra cuánto del presupuesto usó, para ver cuánto queda.
    totales["uso"] = [f"{_mmss(s)} de {_mmss(tiempo.limite_s)}" for s in totales["segundos"]]
    totales["alerta"] = [_alerta(s, tiempo) for s in totales["segundos"]]
    pasos = corridas[corridas["paso"] != "total"].pivot_table(
        index="foto_mes", columns="paso", values="segundos", aggfunc="last").reset_index()
    referencias = {"margen": tiempo.margen_s, "límite": tiempo.limite_s}
    grafico = _grafico_lineas(totales.assign(serie="total"), "foto_mes", "segundos", "serie",
                              "Tiempo total por mes (s)", referencias) if len(totales) else ""
    return f"<h2>Operación</h2>{grafico}{_tabla(totales)}<h3>Segundos por paso</h3>{_tabla(pasos)}"


def _datos(reparaciones: pd.DataFrame, drift: pd.DataFrame) -> str:
    html = f"<h2>Datos</h2><h3>Reparaciones</h3>{_tabla(reparaciones, 'ninguna anomalía')}"
    if len(drift):
        maximo = drift.groupby(["foto_mes", "contra"], as_index=False)["psi"].max()
        html += _grafico_lineas(maximo, "foto_mes", "psi", "contra", "PSI máximo por mes", {"PSI alto": 0.25})
        top = drift.sort_values("psi", ascending=False).groupby(["foto_mes", "contra"]).head(10)
        html += f"<h3>Variables con más drift (top 10 por mes)</h3>{_tabla(top)}"
    return html


def _scores(scores: pd.DataFrame, solapamiento: pd.DataFrame) -> str:
    return (f"<h2>Scores</h2>{_tabla(scores)}"
            f"<h3>Solapamiento de enviados (Jaccard)</h3>{_tabla(solapamiento)}")


def _resultados(maduras: pd.DataFrame) -> str:
    if not len(maduras):
        return f"<h2>Resultados con clase</h2><p>{SIN_CLASE}</p>"
    grafico = _grafico_lineas(maduras, "foto_mes", "ganancia_real", "estrategia", "Ganancia real por mes")
    return f"<h2>Resultados con clase</h2>{grafico}{_tabla(maduras)}"


def _avisos(avisos: list[str]) -> str:
    """Lo que está pendiente de decidir (por ejemplo, un corte provisorio): va arriba de todo."""
    if not avisos:
        return ""
    items = "".join(f"<li>{a}</li>" for a in avisos)
    return f"<div style='border:2px solid #c00;padding:4px 12px;margin:8px 0'><b>PENDIENTE</b><ul>{items}</ul></div>"


def generar_reporte(tablas: dict[str, pd.DataFrame], destino: Path, tiempo: Tiempo,
                    avisos: list[str] | None = None) -> Path:
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    for nombre, df in tablas.items():
        df.to_csv(destino / f"{nombre}.csv", index=False)
    cuerpo = (_operacion(tablas["corridas"], tiempo) + _datos(tablas["reparaciones"], tablas["drift"])
              + _scores(tablas["scores"], tablas["solapamiento"]) + _resultados(tablas["maduras"]))
    html = ("<!doctype html><html lang='es'><head><meta charset='utf-8'><title>Pipeline churn — reporte</title>"
            "<style>body{font-family:sans-serif;max-width:1100px;margin:auto}"
            "table{border-collapse:collapse;font-size:12px}td,th{border:1px solid #ccc;padding:2px 6px}</style>"
            f"</head><body><h1>Pipeline churn — reporte acumulativo</h1>{_avisos(avisos or [])}{cuerpo}</body></html>")
    ruta = destino / "index.html"
    ruta.write_text(html, encoding="utf-8")
    return ruta
