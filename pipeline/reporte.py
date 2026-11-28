"""Reporte acumulativo: un index.html autocontenido + un CSV por tabla (ADR 0014).

Se regenera ENTERO en cada corrida desde las tablas guardadas, así es idempotente: procesar
el mismo mes dos veces da el mismo reporte. Lo estético no importa (la consigna dice que un
Excel puede sacar la nota máxima); importa qué informa:
- Operación: ¿cuánto tardó cada mes y cada paso? ¿Se pasó de los 5 min?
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

LIMITE_SEGUNDOS = 300  # ADR 0005: menos de 5 min por mes
SIN_CLASE = "todavía no hay meses con clase completa"


def _png(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=90, bbox_inches="tight")
    plt.close(fig)
    return f'<img src="data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}">'


def _tabla(df: pd.DataFrame, vacia: str = "sin datos") -> str:
    return df.to_html(index=False, float_format=lambda x: f"{x:,.4g}") if len(df) else f"<p>{vacia}</p>"


def _grafico_lineas(df, x, y, serie, titulo, linea=None) -> str:
    fig, ax = plt.subplots(figsize=(7, 3))
    for nombre, g in df.groupby(serie):
        ax.plot(g[x].astype(str), g[y], marker="o", label=str(nombre))
    if linea is not None:
        ax.axhline(linea, color="red", linestyle="--", label=f"límite {linea}")
    ax.set_title(titulo)
    ax.legend(fontsize=7)
    return _png(fig)


def _operacion(corridas: pd.DataFrame) -> str:
    totales = corridas[corridas["paso"] == "total"][["foto_mes", "segundos"]].copy()
    totales["alerta"] = ["SUPERA 5 MIN" if s > LIMITE_SEGUNDOS else "" for s in totales["segundos"]]
    pasos = corridas[corridas["paso"] != "total"].pivot_table(
        index="foto_mes", columns="paso", values="segundos", aggfunc="last").reset_index()
    grafico = _grafico_lineas(totales.assign(serie="total"), "foto_mes", "segundos", "serie",
                              "Tiempo total por mes (s)", LIMITE_SEGUNDOS) if len(totales) else ""
    return f"<h2>Operación</h2>{grafico}{_tabla(totales)}<h3>Segundos por paso</h3>{_tabla(pasos)}"


def _datos(reparaciones: pd.DataFrame, drift: pd.DataFrame) -> str:
    html = f"<h2>Datos</h2><h3>Reparaciones</h3>{_tabla(reparaciones, 'ninguna anomalía')}"
    if len(drift):
        maximo = drift.groupby(["foto_mes", "contra"], as_index=False)["psi"].max()
        html += _grafico_lineas(maximo, "foto_mes", "psi", "contra", "PSI máximo por mes", 0.25)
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


def generar_reporte(tablas: dict[str, pd.DataFrame], destino: Path) -> Path:
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    for nombre, df in tablas.items():
        df.to_csv(destino / f"{nombre}.csv", index=False)
    cuerpo = (_operacion(tablas["corridas"]) + _datos(tablas["reparaciones"], tablas["drift"])
              + _scores(tablas["scores"], tablas["solapamiento"]) + _resultados(tablas["maduras"]))
    html = ("<!doctype html><html lang='es'><head><meta charset='utf-8'><title>Pipeline churn — reporte</title>"
            "<style>body{font-family:sans-serif;max-width:1100px;margin:auto}"
            "table{border-collapse:collapse;font-size:12px}td,th{border:1px solid #ccc;padding:2px 6px}</style>"
            f"</head><body><h1>Pipeline churn — reporte acumulativo</h1>{cuerpo}</body></html>")
    ruta = destino / "index.html"
    ruta.write_text(html, encoding="utf-8")
    return ruta
