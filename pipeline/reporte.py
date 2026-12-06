"""Reporte acumulativo: un index.html autocontenido + un CSV por tabla (ADR 0014).

Se regenera ENTERO en cada corrida desde las tablas guardadas, así es idempotente: procesar
el mismo mes dos veces da el mismo reporte. Lo que importa es qué informa y que se lea solo:

  0. Resumen: semáforo del último mes, KPIs y alertas abiertas.
  1. Operación: tiempo contra el límite, tendencia por paso y proyección.
  2. Calidad de datos: qué llegó roto, separado del drift.
  3. Drift: PSI real (sin los artefactos de la reparación) y su evolución.
  4. Scores: distribución como serie de tiempo y solapamiento entre estrategias.
  5. Resultados con clase: curvas de ganancia, pérdida por el corte fijo, comparación.
  6. Evolución acumulada: ganancia, AUC y envíos mes a mes.

Las reglas (umbrales, artefactos, alertas) están en reporte_metricas.py; acá solo se dibuja.

La visual es solo CSS, sin JavaScript ni nada que se baje de internet: el menú lateral es
`position: sticky` con anclas, lo largo va plegado en <details> y los gráficos van como PNG
en base64. Así el archivo se abre igual en cualquier navegador, sin red, y se puede mandar
por mail o subir al bucket tal cual.
"""
import base64
import io
from html import escape
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # sin pantalla: corre igual en la nube
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from pipeline import reporte_metricas as rm  # noqa: E402
from pipeline.config_produccion import Tiempo  # noqa: E402
from pipeline.madurar import COLUMNAS_CURVA  # noqa: E402

SIN_CLASE = "todavía no hay meses con clase completa"

# --- Paleta ------------------------------------------------------------------
# Colores de estado (semáforo): reservados, nunca se usan para una serie. Siempre van con
# su etiqueta escrita (ROJO, AMARILLO…): el color no es lo único que dice el nivel.
COLORES = {"rojo": "#d03b3b", "amarillo": "#fab219", "verde": "#0ca30c"}
# Series en orden fijo (paleta validada para daltonismo entre vecinos). La campeona siempre
# toma el primero, así se reconoce en todos los gráficos.
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
TINTA, TINTA_2, TENUE, GRILLA, EJE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"

ESTILO_GRAFICOS = {
    "font.family": "sans-serif",
    "font.sans-serif": ["Segoe UI", "Helvetica Neue", "Arial", "DejaVu Sans"],
    "font.size": 8, "axes.titlesize": 10, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.titlecolor": TINTA, "axes.labelcolor": TINTA_2, "axes.edgecolor": EJE,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRILLA, "grid.linewidth": 0.6,
    "xtick.color": TENUE, "ytick.color": TENUE, "xtick.labelsize": 7, "ytick.labelsize": 7,
    "lines.linewidth": 2, "lines.markersize": 4,
    "legend.frameon": False, "legend.fontsize": 7,
    "figure.facecolor": "none", "axes.facecolor": "none", "savefig.transparent": True,
}

CSS = """
:root{--fondo:#f4f5f7;--card:#fff;--tinta:#0b0b0b;--tinta2:#52514e;--tenue:#898781;--borde:#e6e6e2;
--nav:#15171c;--nav-tinta:#c4c7cf;--acento:#2a78d6;--rojo:#d03b3b;--amarillo:#fab219;--verde:#0ca30c}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--fondo);
color:var(--tinta);font-size:14px;line-height:1.5;display:grid;grid-template-columns:250px minmax(0,1fr)}
code{font-family:ui-monospace,Consolas,monospace;font-size:.92em;background:#f0f0ec;padding:1px 4px;border-radius:4px}
/* menú lateral */
nav{position:sticky;top:0;height:100vh;overflow-y:auto;background:var(--nav);color:var(--nav-tinta);
padding:22px 16px;display:flex;flex-direction:column;gap:18px}
.marca{color:#fff;font-weight:700;font-size:16px;line-height:1.2}
.marca small{display:block;color:var(--nav-tinta);font-weight:400;font-size:12px;margin-top:2px}
.nav-estado{background:#1f2229;border-radius:10px;padding:10px 12px;font-size:12px}
.nav-estado b{color:#fff}
nav ol{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:2px}
nav ol a{display:flex;align-items:center;gap:10px;color:var(--nav-tinta);text-decoration:none;
padding:7px 10px;border-radius:8px;font-size:13px}
nav ol a:hover{background:#262a33;color:#fff}
nav ol a span{display:inline-grid;place-items:center;width:22px;height:22px;border-radius:6px;
background:#262a33;color:#fff;font-size:11px;font-weight:700}
.nav-meses h4{margin:0 0 6px;font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:var(--tenue)}
.nav-meses ul{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:1fr 1fr;gap:4px 10px}
.nav-meses li{display:flex;align-items:center;gap:6px;font-size:12px;font-variant-numeric:tabular-nums}
.nav-pie{margin-top:auto;font-size:11px;color:var(--tenue)}
/* contenido */
main{padding:28px 36px 60px;max-width:1280px;width:100%}
header.pagina{margin-bottom:22px}
header.pagina h1{margin:0;font-size:24px;letter-spacing:-.01em}
header.pagina p{margin:4px 0 0;color:var(--tinta2)}
section{background:var(--card);border:1px solid var(--borde);border-radius:14px;padding:22px 26px;
margin-bottom:22px;scroll-margin-top:16px;box-shadow:0 1px 2px rgba(0,0,0,.03)}
.sec-cab{display:flex;align-items:flex-start;gap:14px;margin-bottom:14px;padding-bottom:12px;
border-bottom:1px solid var(--borde)}
.sec-num{flex:none;display:grid;place-items:center;width:34px;height:34px;border-radius:9px;
background:#eaf1fb;color:var(--acento);font-weight:700}
.sec-cab h2{margin:0;font-size:19px}
.sec-cab p{margin:2px 0 0;color:var(--tinta2);font-size:13px}
h3{font-size:14px;margin:22px 0 8px;color:var(--tinta)}
/* semáforo y pastillas */
.pill{display:inline-flex;align-items:center;gap:5px;padding:1px 9px;border-radius:999px;font-size:11px;
font-weight:700;letter-spacing:.03em;color:#fff;white-space:nowrap}
.pill.amarillo,.punto.amarillo{color:#0b0b0b}
.rojo.pill,.punto.rojo{background:var(--rojo)} .amarillo.pill,.punto.amarillo{background:var(--amarillo)}
.verde.pill,.punto.verde{background:var(--verde)}
.punto{display:inline-block;width:9px;height:9px;border-radius:50%;flex:none}
.semaforo{display:inline-flex;align-items:center;gap:8px;padding:5px 14px;border-radius:999px;
color:#fff;font-weight:700;font-size:13px}
.semaforo.amarillo{color:#0b0b0b}
.hero{display:flex;align-items:center;gap:16px;padding:14px 18px;border-radius:12px;margin-bottom:16px;
border:1px solid var(--borde);border-left-width:6px}
.hero.rojo{border-left-color:var(--rojo);background:#fdf3f3}
.hero.amarillo{border-left-color:var(--amarillo);background:#fff9ea}
.hero.verde{border-left-color:var(--verde);background:#f1faf1}
.hero .semaforo{font-size:15px;padding:7px 16px}
/* KPIs */
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(190px,100%),1fr));gap:12px;margin:4px 0 8px}
.kpi{border:1px solid var(--borde);border-radius:12px;padding:12px 14px;background:#fcfcfb}
.kpi-etiqueta{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--tenue)}
.kpi-valor{font-size:24px;font-weight:700;letter-spacing:-.01em;font-variant-numeric:tabular-nums;margin-top:2px}
.kpi-detalle{font-size:12px;color:var(--tinta2)}
.barra{height:6px;background:#ecece8;border-radius:99px;overflow:hidden;margin-top:8px}
.barra div{height:100%;border-radius:99px}
/* alertas */
.alertas{display:flex;flex-direction:column;gap:8px}
.alerta{display:grid;grid-template-columns:auto auto 1fr;gap:4px 12px;align-items:baseline;padding:10px 14px;
border:1px solid var(--borde);border-left-width:4px;border-radius:10px;background:#fcfcfb}
.alerta.rojo{border-left-color:var(--rojo)} .alerta.amarillo{border-left-color:var(--amarillo)}
.alerta-mes{font-weight:700;font-variant-numeric:tabular-nums}
.alerta-msg{grid-column:1/-1;color:var(--tinta2);font-size:13px}
.vacio{padding:10px 14px;border:1px dashed var(--borde);border-radius:10px;color:var(--tinta2);background:#fcfcfb}
.vacio.ok{border-color:#bfe3bf;background:#f1faf1;color:#1f6b1f}
/* notas */
.nota{display:flex;gap:10px;padding:10px 14px;border-radius:10px;background:#f2f6fc;border:1px solid #dbe6f5;
color:#233246;font-size:13px;margin:10px 0}
.nota::before{content:"i";flex:none;display:grid;place-items:center;width:18px;height:18px;border-radius:50%;
background:var(--acento);color:#fff;font-weight:700;font-size:11px;font-family:Georgia,serif;margin-top:1px}
.nota.lectura{background:#fff8ec;border-color:#f6e2b8;color:#4a3712}
.nota.lectura::before{content:"→";background:#c98500;font-family:inherit}
.pendiente{border:1px solid #f0c36a;border-left:6px solid var(--amarillo);background:#fff9ea;border-radius:12px;
padding:12px 18px;margin-bottom:22px}
.pendiente ul{margin:6px 0 0;padding-left:20px}
/* tablas */
.tabla{overflow:auto;max-height:520px;border:1px solid var(--borde);border-radius:10px;margin:8px 0}
table{border-collapse:collapse;width:100%;font-size:12px}
th{position:sticky;top:0;background:#f7f7f5;color:var(--tinta2);font-weight:600;text-align:left;
padding:7px 10px;border-bottom:1px solid var(--borde);white-space:nowrap}
td{padding:6px 10px;border-bottom:1px solid #f0f0ec;vertical-align:top}
tbody tr:nth-child(even){background:#fbfbfa} tbody tr:hover{background:#eef4fc}
tbody tr:last-child td{border-bottom:none}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
/* gráficos y grilla */
figure{margin:10px 0}
figure img{max-width:100%;height:auto;display:block}
.grilla{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(380px,100%),1fr));gap:18px;align-items:start}
/* plegables */
details{border:1px solid var(--borde);border-radius:10px;margin:8px 0;background:#fcfcfb}
summary{cursor:pointer;padding:9px 14px;font-weight:600;font-size:13px;list-style:none;display:flex;
align-items:center;gap:8px}
summary::-webkit-details-marker{display:none}
summary::before{content:"›";display:inline-block;transition:transform .15s;color:var(--tenue);font-size:16px}
details[open]>summary::before{transform:rotate(90deg)}
details>:not(summary){margin:0 14px 12px}
@media (max-width:900px){
body{display:block}
nav{position:sticky;height:auto;z-index:2;padding:10px 12px;flex-direction:row;flex-wrap:wrap;align-items:center;gap:10px}
nav ol{flex-direction:row;flex-wrap:wrap}
.nav-meses,.nav-pie,.nav-estado{display:none}
main{padding:18px 14px}
section{padding:16px;scroll-margin-top:80px}
}
@media print{body{display:block;background:#fff}nav{display:none}section{break-inside:avoid;box-shadow:none}}
"""


# --- Piezas de HTML ----------------------------------------------------------

class _Html(str):
    """Texto que ya es HTML (una pastilla, un link): _tabla no lo escapa."""


def _pill(nivel: str, texto: str | None = None) -> _Html:
    return _Html(f"<span class='pill {nivel}'>{escape(texto or nivel.upper())}</span>")


def _celda(valor) -> str:
    if isinstance(valor, _Html):
        return valor
    if isinstance(valor, (bool, np.bool_)):
        return "sí" if valor else "no"
    if pd.api.types.is_scalar(valor) and pd.isna(valor):
        return "—"
    if isinstance(valor, float):
        return f"{valor:,.4g}"
    return escape(str(valor))


def _tabla(df: pd.DataFrame, vacia: str = "sin datos") -> str:
    """Tabla con cabecera fija y números alineados a la derecha (columnas numéricas)."""
    if not len(df):
        return _vacio(vacia)
    numericas = [pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])
                 for c in df.columns]
    clase = ["num" if n else "" for n in numericas]
    cabecera = "".join(f"<th class='{k}'>{escape(str(c))}</th>" for c, k in zip(df.columns, clase))
    filas = "".join("<tr>" + "".join(f"<td class='{k}'>{_celda(v)}</td>" for v, k in zip(fila, clase)) + "</tr>"
                    for fila in df.itertuples(index=False))
    return f"<div class='tabla'><table><thead><tr>{cabecera}</tr></thead><tbody>{filas}</tbody></table></div>"


def _vacio(texto: str, ok: bool = False) -> str:
    return f"<p class='vacio{' ok' if ok else ''}'>{texto}</p>"


def _plegable(titulo: str, html: str) -> str:
    return f"<details><summary>{titulo}</summary>{html}</details>"


def _nota(texto: str, tipo: str = "info") -> str:
    """Callout. `info` explica cómo leer algo; `lectura` es una conclusión automática del reporte."""
    return f"<div class='nota {tipo}'><div>{texto}</div></div>"


def _semaforo(nivel: str, texto: str) -> str:
    return f"<span class='semaforo {nivel}' style='background:{COLORES[nivel]}'>{texto}</span>"


def _grilla(*bloques: str) -> str:
    """Bloques lado a lado cuando entran; uno abajo del otro si la pantalla es angosta."""
    return "<div class='grilla'>" + "".join(f"<div>{b}</div>" for b in bloques if b) + "</div>"


def _kpis(tarjetas: list[dict]) -> str:
    """Tarjetas con etiqueta, valor grande, detalle y (opcional) una barra de progreso."""
    html = ""
    for t in tarjetas:
        barra = ""
        if t.get("barra") is not None:
            ancho = max(0.0, min(float(t["barra"]), 1.0)) * 100
            barra = (f"<div class='barra'><div style='width:{ancho:.1f}%;"
                     f"background:{t.get('color', SERIES[0])}'></div></div>")
        html += (f"<div class='kpi'><div class='kpi-etiqueta'>{t['etiqueta']}</div>"
                 f"<div class='kpi-valor'>{t['valor']}</div>"
                 f"<div class='kpi-detalle'>{t.get('detalle', '')}</div>{barra}</div>")
    return f"<div class='kpis'>{html}</div>"


def _alertas_html(df: pd.DataFrame, vacia: str) -> str:
    if df.empty:
        return _vacio(f"✓ {vacia}", ok=True)
    return "<div class='alertas'>" + "".join(
        f"<div class='alerta {a.nivel}'>{_pill(a.nivel)}<span class='alerta-mes'>{a.foto_mes}</span>"
        f"<b>{escape(a.etiqueta)}</b><div class='alerta-msg'>{escape(a.mensaje)}</div></div>"
        for a in df.itertuples(index=False)) + "</div>"


def _pct(x) -> str:
    return "—" if pd.isna(x) else f"{x:.1%}".replace(".", ",")


def _en_millones(df: pd.DataFrame, columnas) -> pd.DataFrame:
    """Copia para mostrar: las columnas de plata como texto en millones."""
    df = df.copy()
    for c in columnas:
        if c in df.columns:
            df[c] = df[c].map(rm._millones)
    return df


# --- Gráficos ----------------------------------------------------------------

def _png(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    return f'<figure><img alt="" src="data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}"></figure>'


def _colores(nombres, campeona: str) -> dict:
    """Color fijo por serie: primero las de la campeona, el resto por nombre (no por rango)."""
    orden = sorted({str(n) for n in nombres}, key=lambda n: (not n.startswith(campeona or "\0"), n))
    return {n: SERIES[i % len(SERIES)] for i, n in enumerate(orden)}


def _referencia(ax, valor, etiqueta, color=TENUE):
    """Línea horizontal de referencia con su etiqueta pegada a la línea (no en la leyenda)."""
    ax.axhline(valor, color=color, linestyle=(0, (4, 3)), linewidth=1)
    ax.text(0.995, valor, etiqueta, transform=ax.get_yaxis_transform(), ha="right", va="bottom",
            fontsize=7, color=color)


def _lineas(ax, df, x, y, serie, titulo, lineas=None, log=False, campeona=""):
    """Una línea por serie con los meses como categorías ordenadas (aunque falten en alguna serie)."""
    meses = sorted(df[x].unique())
    posicion = {m: i for i, m in enumerate(meses)}
    colores = _colores(df[serie].unique(), campeona)
    orden = list(colores)
    for nombre, g in df.sort_values(x).groupby(serie):
        # pasadas las 8 series los colores se repiten: la segunda vuelta va punteada para distinguirla
        punteada = "óptim" in str(nombre) or orden.index(str(nombre)) >= len(SERIES)
        ax.plot([posicion[m] for m in g[x]], g[y], marker="o", label=str(nombre), color=colores[str(nombre)],
                linestyle="--" if punteada else "-")
    for etiqueta, valor in (lineas or {}).items():
        _referencia(ax, valor, etiqueta, COLORES["rojo"] if etiqueta.startswith("límite") else TENUE)
    ax.set_xticks(range(len(meses)), [str(m) for m in meses], rotation=45)
    if log:
        ax.set_yscale("symlog", linthresh=0.01)  # symlog: el PSI puede ser 0
        ax.set_ylim(bottom=0)  # los valores nunca son negativos: sin la mitad de abajo del eje
    ax.set_title(titulo)
    if len(colores) > 3:  # muchas series: la leyenda afuera, a la derecha, para no tapar las líneas
        ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1))
    elif len(colores) > 1:  # con una sola serie el título ya la nombra
        ax.legend(loc="best")


def _grafico(df, x, y, serie, titulo, lineas=None, log=False, ancho=7, campeona="") -> str:
    fig, ax = plt.subplots(figsize=(ancho, 3))
    _lineas(ax, df, x, y, serie, titulo, lineas, log, campeona)
    return _png(fig)


def _paneles(paneles, ancho=4) -> str:
    """Varios gráficos de líneas lado a lado: cada panel es un dict de argumentos de _lineas."""
    fig, axs = plt.subplots(1, len(paneles), figsize=(ancho * len(paneles), 3), squeeze=False)
    for ax, p in zip(axs[0], paneles):
        _lineas(ax, **p)
    fig.tight_layout(w_pad=2.5)
    return _png(fig)


# --- Secciones (cada una devuelve su cuerpo; el marco lo pone _seccion) -------

def _resumen(c) -> str:
    totales = c["totales"]
    if totales.empty:
        return _vacio("sin meses procesados")
    ultimo = int(totales.index.max())
    segundos, tiempo, alertas = float(totales[ultimo]), c["tiempo"], c["alertas"]
    nivel = rm.semaforo(alertas, ultimo)
    envios = c["scores"].loc[(c["scores"]["foto_mes"] == ultimo) & (c["scores"]["estrategia"] == c["campeona"]),
                             "envios"]
    uso = segundos / tiempo.limite_s
    color_tiempo = (COLORES["rojo"] if segundos > tiempo.limite_s
                    else COLORES["amarillo"] if segundos > tiempo.margen_s
                    else COLORES["verde"])
    tarjetas = [
        dict(etiqueta="Tiempo total", valor=rm._mmss(segundos), barra=uso, color=color_tiempo,
             detalle=f"de {rm._mmss(tiempo.limite_s)} ({_pct(uso)} del límite)"),
        dict(etiqueta="Envíos de la campeona", valor=rm._entero(envios.iloc[0]) if len(envios) else "—",
             detalle=f"en {ultimo}"),
        dict(etiqueta="Variables reparadas", valor=str(int((c["reparaciones"]["foto_mes"] == ultimo).sum())),
             detalle=f"en {ultimo}")]
    camp = c["maduras"][c["maduras"]["estrategia"] == c["campeona"]]
    ultimo_maduro = None
    if len(camp):
        u = camp.loc[camp["foto_mes"].idxmax()]
        ultimo_maduro = int(u["foto_mes"])
        real, optima = camp["ganancia_real"].sum(), camp["ganancia_optima"].sum()
        tarjetas += [
            dict(etiqueta="Ganancia real", valor=rm._millones(u["ganancia_real"]),
                 detalle=f"de {rm._millones(u['ganancia_optima'])} posibles ({ultimo_maduro}, último mes con clase)",
                 barra=u["ganancia_real"] / u["ganancia_optima"] if u["ganancia_optima"] else None),
            dict(etiqueta="Ganancia acumulada", valor=rm._millones(real), barra=real / optima if optima else None,
                 detalle=f"de {rm._millones(optima)} posibles ({_pct(real / optima)}; {len(camp)} meses con clase)")]
    else:
        tarjetas.append(dict(etiqueta="Ganancia real", valor="—", detalle=SIN_CLASE))
    abiertas = alertas[(alertas["foto_mes"] == ultimo)
                       | ((alertas["tipo"] == "corte") & (alertas["foto_mes"] == ultimo_maduro))]
    rojas = alertas[(alertas["nivel"] == "rojo") & (alertas["foto_mes"] != ultimo)]
    hero = (f"<div class='hero {nivel}'>{_semaforo(nivel, f'{ultimo}: {nivel.upper()}')}"
            f"<div>campeona: <b>{c['campeona']}</b><br><span style='color:var(--tinta2)'>"
            f"{len(abiertas)} alerta{'s' if len(abiertas) != 1 else ''} abierta{'s' if len(abiertas) != 1 else ''}"
            f"</span></div></div>")
    return (hero + _kpis(tarjetas)
            + f"<h3>Alertas abiertas</h3>{_alertas_html(abiertas, 'Ninguna alerta abierta')}"
            + f"<h3>Alertas rojas de meses anteriores</h3>{_alertas_html(rojas, 'Ninguna')}")


def _operacion(c) -> str:
    corridas, tiempo, totales = c["corridas"], c["tiempo"], c["totales"]
    tabla = totales.rename("segundos").reset_index()
    # Un mes corto no es un error: se muestra cuánto del presupuesto usó, para ver cuánto queda
    tabla["uso"] = [f"{rm._mmss(s)} de {rm._mmss(tiempo.limite_s)}" for s in tabla["segundos"]]
    tabla["uso_del_limite"] = (tabla["segundos"] / tiempo.limite_s).map(_pct)
    tabla["quedan_s"] = tiempo.limite_s - tabla["segundos"]
    # una pastilla por alerta del mes, con el color de su nivel
    pastillas = {}
    for a in c["alertas"].itertuples(index=False):
        pastillas[a.foto_mes] = pastillas.get(a.foto_mes, "") + _pill(a.nivel, a.etiqueta) + " "
    # dtype=object: pandas 3 convertiría la lista a `str` y perdería la marca de _Html (saldría escapado)
    tabla["alerta"] = pd.Series([_Html(pastillas.get(m, "")) for m in tabla["foto_mes"]], index=tabla.index,
                                dtype=object)
    tendencia = rm.tendencia_pasos(corridas, tiempo.limite_s)
    proyeccion = ""
    if len(tendencia):
        total = tendencia[tendencia["paso"] == "total"]
        if len(total) and total["pendiente_s_mes"].iloc[0] > 0:
            m = total["meses_hasta_limite"].iloc[0]
            ritmo = f"{total['pendiente_s_mes'].iloc[0]:.1f} s por mes"
            if total["ultimo_s"].iloc[0] > tiempo.limite_s:
                proyeccion = f"El total <b>ya superó el límite</b> y crece {ritmo}."
            else:
                proyeccion = f"A este ritmo (+{ritmo}), el total llega al límite en unos <b>{m:.0f} meses</b>."
        else:
            proyeccion = "El tiempo total no crece: no hay proyección de llegar al límite."
    html = ""
    if len(tabla):
        grafico = _grafico(tabla.assign(serie="total"), "foto_mes", "segundos", "serie",
                           "Tiempo total por mes (s)",
                           {f"límite {tiempo.limite_s} s": tiempo.limite_s,
                            f"margen {tiempo.margen_s} s": tiempo.margen_s})
        html += _grilla(grafico, (_nota(proyeccion, "lectura") if proyeccion else "")
                        + _nota(f"Presupuesto por mes (ADR 0018, <code>tiempo</code> en <code>produccion.yaml</code>): "
                                f"el trabajo planificado termina en {rm._mmss(tiempo.margen_s)} (pasarlo es "
                                f"amarillo) y el límite de la consigna es {rm._mmss(tiempo.limite_s)} (rojo)."))
    html += _tabla(tabla)
    pasos = corridas[corridas["paso"] != "total"]
    if len(pasos):
        html += "<h3>Segundos por paso</h3>"
        html += _grafico(pasos, "foto_mes", "segundos", "paso", "Segundos por paso (escala log)", log=True, ancho=9)
        html += _plegable("Segundos por paso, tabla", _tabla(pasos.pivot_table(
            index="foto_mes", columns="paso", values="segundos", aggfunc="last").reset_index()))
    if len(tendencia):
        html += ("<h3>Tendencia por paso</h3>"
                 + _nota("<b>meses_hasta_limite</b>: si solo ese paso siguiera creciendo así, en cuántos meses "
                         "se comería el tiempo que queda hasta el límite (0: el total ya lo superó).")
                 + _tabla(tendencia))
    return html + _nota(
        "Todos los meses de la tabla terminaron <b>ok</b>: corridas/ solo registra los que cierran (los fallidos "
        "se ven con <code>operar estado</code>). El paso <code>reporte</code> del mes actual no figura: se mide "
        "después de armar este reporte.")


def _datos(c) -> str:
    resumen, reparaciones = c["resumen_datos"], c["reparaciones"]
    html = _nota("Lo que llegó roto en el archivo y qué hizo <code>reparar</code> (ADR 0008). Una columna "
                 "reparada a nulo NO es drift: el PSI que da se separa en la sección de drift.")
    vista = resumen.copy()
    for col in ("pct_reparadas", "pct_nulos_medio"):
        if col in vista.columns:
            vista[col] = vista[col].map(_pct)
    html += _tabla(vista, "sin datos")
    if len(reparaciones):
        html += "<h3>Detalle por mes</h3>" + "".join(
            _plegable(f"{mes}: {len(g)} columna{'s' if len(g) != 1 else ''} reparada{'s' if len(g) != 1 else ''}",
                      _tabla(g.drop(columns="foto_mes")))
            for mes, g in reparaciones.groupby("foto_mes"))
    else:
        html += _vacio("✓ ninguna anomalía", ok=True)
    return html


def _drift(c) -> str:
    d = c["drift_marcado"]
    if d.empty:
        return _vacio("sin datos")
    html = _nota(f"PSI real = sin los artefactos: variables reparadas en el mes (o en el mes anterior, para la "
                 f"comparación contra él). El tope teórico del PSI es {rm.TOPE_PSI:.2f}; llegar ahí es una "
                 f"variable rota, no drift. <b>recurrente</b>: ya venía alta en ≥ la mitad de los meses previos "
                 f"(se muestra, no se alerta).")
    real = d[~d["artefacto"]]
    if len(real):
        maximo = real.groupby(["foto_mes", "contra"], as_index=False)["psi"].max()
        html += _grafico(maximo, "foto_mes", "psi", "contra", "PSI real máximo por mes (escala log)",
                         {f"PSI {rm.PSI_ALTO}": rm.PSI_ALTO}, log=True, ancho=9)
        base = real[real["contra"] != "mes_anterior"]
        criticas = base.groupby("variable")["psi"].max().sort_values(ascending=False).head(6).index
        if len(criticas):
            html += _grafico(base[base["variable"].isin(criticas)], "foto_mes", "psi", "variable",
                             f"PSI real de las {len(criticas)} variables críticas, contra 201912 (escala log)",
                             {f"PSI {rm.PSI_ALTO}": rm.PSI_ALTO}, log=True, ancho=9)
        top = (real.sort_values("psi", ascending=False).groupby(["foto_mes", "contra"]).head(10)
               .sort_values(["foto_mes", "contra", "psi"], ascending=[True, True, False]))
        columnas = [x for x in ["contra", "variable", "psi", "nulos_ref", "nulos_actual", "recurrente"]
                    if x in top.columns]
        meses = sorted(top["foto_mes"].unique())
        for mes in meses:
            bloque = _tabla(top.loc[top["foto_mes"] == mes, columnas])
            html += (f"<h3>Top 10 de PSI real, {mes}</h3>{bloque}" if mes == meses[-1]
                     else _plegable(f"Top 10 de PSI real, {mes}", bloque))
    artefactos = d[d["artefacto"]]
    if len(artefactos):
        conteo = (artefactos.groupby("foto_mes").agg(variables=("variable", "nunique"),
                                                     capeadas=("capeado", "sum")).reset_index())
        html += (f"<h3>Artefactos de dato roto (no son drift)</h3>{_tabla(conteo)}"
                 + _plegable("Detalle de los artefactos",
                             _tabla(artefactos[[x for x in ["foto_mes", "contra", "variable", "psi", "capeado"]
                                                if x in artefactos.columns]])))
    return html


def _scores(c) -> str:
    scores, campeona = c["scores"], c["campeona"]
    if scores.empty:
        return _vacio("sin datos")
    html = _paneles([dict(df=scores, x="foto_mes", y=q, serie="estrategia", titulo=f"{q} de la probabilidad",
                          campeona=campeona) for q in ("p50", "p90", "p99")])
    salto = rm.salto_score(scores, campeona)
    vista = scores.copy()
    vista["p50_vs_habitual"] = vista["foto_mes"].map(salto).where(vista["estrategia"] == campeona)
    html += _nota(f"<b>p50_vs_habitual</b>: p50 de la campeona dividido la mediana de los meses anteriores. "
                  f"Fuera de [{1 / rm.SALTO_SCORE:.2f}; {rm.SALTO_SCORE}] es un salto: mirar primero Calidad de datos.")
    html += _tabla(vista)
    solapamiento = c["solapamiento"]
    if len(solapamiento):
        jac = rm.lectura_jaccard(solapamiento)
        jac["par"] = jac["estrategia_a"] + " vs " + jac["estrategia_b"]
        grafico = _grafico(jac, "foto_mes", "jaccard_top", "par", "Jaccard de los enviados",
                           {f"redundantes ≥ {rm.JACCARD_REDUNDANTE}": rm.JACCARD_REDUNDANTE}, ancho=6)
        html += ("<h3>Solapamiento de enviados (Jaccard)</h3>"
                 + _grilla(grafico, _nota("Qué fracción de los clientes enviados comparten las estrategias. "
                                          "Cerca de 1, la segunda casi no aporta información nueva.")
                           + _tabla(jac.drop(columns="par"))))
    return html


def _resultados(c) -> str:
    maduras, curvas, campeona = c["maduras"], c["curvas"], c["campeona"]
    html = _nota("La clase de un mes se completa dos meses después (BAJA_2 = está en m+1 y no en m+2): "
                 "los dos últimos meses procesados todavía no tienen resultados.")
    if maduras.empty:
        return html + _vacio(SIN_CLASE)
    if len(curvas):
        meses = sorted(curvas["foto_mes"].unique())
        colores = _colores(curvas["estrategia"].unique(), campeona)
        fig, axs = plt.subplots(1, len(meses), figsize=(3.4 * len(meses), 3), squeeze=False, sharey=True)
        for ax, mes in zip(axs[0], meses):
            for estrategia, g in curvas[curvas["foto_mes"] == mes].groupby("estrategia"):
                color = colores[str(estrategia)]
                ax.plot(g["envios"], g["ganancia"] / 1e6, label=estrategia, color=color)
                m = maduras[(maduras["foto_mes"] == mes) & (maduras["estrategia"] == estrategia)]
                if len(m):
                    ax.scatter(m["envios_optimo"], m["ganancia_optima"] / 1e6, marker="*", s=110,
                               color=color, edgecolor="white", linewidth=0.8, zorder=3)
                    ax.scatter(m["envios"], m["ganancia_real"] / 1e6, marker="o", s=34,
                               color=color, edgecolor="white", linewidth=0.8, zorder=3)
            elegido = maduras.loc[(maduras["foto_mes"] == mes) & (maduras["estrategia"] == campeona), "envios"]
            if len(elegido):
                ax.axvline(elegido.iloc[0], color=TENUE, linestyle=(0, (4, 3)), linewidth=1)
            ax.set_title(str(mes))
            ax.set_xlabel("envíos")
        axs[0][0].set_ylabel("ganancia (M)")
        if len(colores) > 1:
            axs[0][0].legend(loc="lower left")
        fig.tight_layout(w_pad=1.5)
        html += ("<h3>Curvas de ganancia</h3>" + _png(fig)
                 + _nota("Curva de ganancia por mes. ★ = óptimo de cada estrategia; ● = lo que se envió; "
                         "línea gris punteada = el corte de la campeona."))
    else:
        html += _vacio("sin curvas: los meses procesados antes de guardarlas no las tienen")
    perdida = rm.perdida_corte(maduras)
    camp = perdida[perdida["estrategia"] == campeona]
    html += "<h3>Pérdida por el corte fijo</h3>"
    if len(camp):
        peor = camp.loc[camp["gap_ganancia"].idxmax()]
        html += _nota(f"Con el corte fijo, <b>{campeona}</b> deja de ganar "
                      f"<b>{rm._millones(camp['gap_ganancia'].sum())}</b> en {len(camp)} meses "
                      f"({_pct(camp['gap_ganancia'].sum() / camp['ganancia_optima'].sum())} de la óptima). "
                      f"El peor mes es {int(peor['foto_mes'])}: {rm._millones(peor['gap_ganancia'])}, por "
                      f"{rm._entero(abs(peor['gap_envios']))} envíos de "
                      f"{'más' if peor['gap_envios'] > 0 else 'menos'} (el óptimo fue "
                      f"{rm._entero(peor['envios_optimo'])}).", "lectura")
    vista = perdida.copy()
    vista["gap_pct"] = vista["gap_pct"].map(_pct)
    html += _tabla(_en_millones(vista, ["ganancia_real", "ganancia_optima", "gap_ganancia"]))
    comparacion, texto = rm.comparar_estrategias(maduras)
    if len(comparacion) > 1:
        html += ("<h3>Comparación entre estrategias</h3>" + _nota(texto, "lectura")
                 + _tabla(_en_millones(comparacion, ["ganancia_real", "ganancia_optima"])))
    return html


def _evolucion(c) -> str:
    maduras, campeona = c["maduras"], c["campeona"]
    if maduras.empty:
        return _vacio(SIN_CLASE)
    camp = maduras[maduras["estrategia"] == campeona]
    ganancia = pd.concat([maduras.assign(serie=maduras["estrategia"] + " real", valor=maduras["ganancia_real"] / 1e6),
                          camp.assign(serie=campeona + " óptima", valor=camp["ganancia_optima"] / 1e6)])
    envios = pd.concat([maduras.assign(serie=maduras["estrategia"] + " óptimo", valor=maduras["envios_optimo"]),
                        camp.assign(serie="elegidos", valor=camp["envios"])])
    return _paneles([
        dict(df=ganancia, x="foto_mes", y="valor", serie="serie", titulo="Ganancia por mes (M)", campeona=campeona),
        dict(df=maduras, x="foto_mes", y="auc", serie="estrategia", titulo="AUC por mes", campeona=campeona),
        dict(df=envios, x="foto_mes", y="valor", serie="serie", titulo="Envíos elegidos vs óptimos",
             campeona=campeona)])


# (id del ancla, título en el menú, título de la sección, qué pregunta responde, función)
SECCIONES = [
    ("resumen", "Resumen", "Resumen", "¿Cómo está el último mes y qué hay que mirar?", _resumen),
    ("operacion", "Operación", "Operación", "¿Entra en el límite de tiempo y hacia dónde va?", _operacion),
    ("datos", "Calidad de datos", "Datos: calidad de lo que llegó", "¿Qué llegó roto en el archivo y qué se reparó?",
     _datos),
    ("drift", "Drift", "Drift", "¿Cambió la población, sin contar el dato roto?", _drift),
    ("scores", "Scores", "Scores", "¿Se movió la distribución del score? ¿Coinciden las estrategias?", _scores),
    ("resultados", "Resultados con clase", "Resultados con clase",
     "¿Cuánto se ganó, cuánto se pudo ganar y por qué la diferencia?", _resultados),
    ("evolucion", "Evolución", "Evolución acumulada", "¿Cómo viene mes a mes?", _evolucion),
]


def _seccion(numero: int, ancla: str, titulo: str, pregunta: str, cuerpo: str) -> str:
    return (f"<section id='{ancla}'><div class='sec-cab'><div class='sec-num'>{numero}</div>"
            f"<div><h2>{titulo}</h2><p>{pregunta}</p></div></div>{cuerpo}</section>")


def _menu(c) -> str:
    totales, alertas = c["totales"], c["alertas"]
    links = "".join(f"<li><a href='#{a}'><span>{i}</span>{menu}</a></li>"
                    for i, (a, menu, *_) in enumerate(SECCIONES))
    estado = meses = ""
    if not totales.empty:
        ultimo = int(totales.index.max())
        nivel = rm.semaforo(alertas, ultimo)
        estado = (f"<div class='nav-estado'>{_semaforo(nivel, f'{ultimo}: {nivel.upper()}')}"
                  f"<div style='margin-top:8px'>campeona <b>{escape(c['campeona'])}</b></div></div>")
        filas = "".join(
            f"<li><span class='punto {n}' title='{n}'></span>{m}</li>"
            for m, n in ((int(m), rm.semaforo(alertas, int(m))) for m in sorted(totales.index, reverse=True)))
        meses = f"<div class='nav-meses'><h4>Meses</h4><ul>{filas}</ul></div>"
    return (f"<nav><div class='marca'>Pipeline churn<small>monitoreo de producción</small></div>"
            f"{estado}<ol>{links}</ol>{meses}"
            f"<div class='nav-pie'>Los CSV de cada tabla están al lado de este archivo.</div></nav>")


def _cabecera(c) -> str:
    totales, maduras = c["totales"], c["maduras"]
    if totales.empty:
        detalle = "sin meses procesados"
    else:
        # el último mes y no la hora: el reporte es idempotente, dos corridas dan el mismo archivo
        n_maduros = maduras["foto_mes"].nunique() if len(maduras) else 0
        detalle = (f"Último mes procesado: <b>{int(totales.index.max())}</b> · {len(totales)} meses procesados · "
                   f"{n_maduros} con clase completa")
    return f"<header class='pagina'><h1>Pipeline churn — reporte acumulativo</h1><p>{detalle}</p></header>"


def _avisos(avisos: list[str]) -> str:
    """Lo que está pendiente de decidir (por ejemplo, un corte provisorio): va arriba de todo."""
    if not avisos:
        return ""
    items = "".join(f"<li>{escape(a)}</li>" for a in avisos)
    return f"<div class='pendiente'><b>PENDIENTE</b><ul>{items}</ul></div>"


# --- Entrada -----------------------------------------------------------------

def _campeona(tablas: dict) -> str:
    """La estrategia que define la salida. Si el orquestador no la pasa, la primera por nombre."""
    estrategias = tablas.get("estrategias")
    if estrategias is not None and estrategias["campeona"].any():
        return str(estrategias.loc[estrategias["campeona"], "estrategia"].iloc[0])
    nombres = sorted(set(tablas["scores"].get("estrategia", [])) | set(tablas["maduras"].get("estrategia", [])))
    return nombres[0] if nombres else ""


def generar_reporte(tablas: dict[str, pd.DataFrame], destino: Path, tiempo: Tiempo,
                    avisos: list[str] | None = None) -> Path:
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    corridas, reparaciones, maduras = tablas["corridas"], tablas["reparaciones"], tablas["maduras"]
    campeona = _campeona(tablas)
    drift_marcado = rm.marcar_recurrentes(rm.marcar_artefactos(tablas["drift"], reparaciones))
    alertas = rm.alertas(corridas, reparaciones, drift_marcado, tablas["scores"], maduras, campeona, tiempo)
    contexto = {
        "tiempo": tiempo, "campeona": campeona, "alertas": alertas, "corridas": corridas,
        "totales": corridas[corridas["paso"] == "total"].groupby("foto_mes")["segundos"].last(),
        "reparaciones": reparaciones, "drift_marcado": drift_marcado,
        "resumen_datos": rm.resumen_datos(reparaciones, tablas["drift"]),
        "scores": tablas["scores"], "solapamiento": tablas["solapamiento"], "maduras": maduras,
        "curvas": tablas.get("curvas", pd.DataFrame(columns=COLUMNAS_CURVA)),
    }
    # Las tablas que llegan y las derivadas, como CSV al lado (para quien quiera mirarlas en Excel)
    for nombre, df in (tablas | {"alertas": alertas, "drift_marcado": drift_marcado}).items():
        df.to_csv(destino / f"{nombre}.csv", index=False)
    # El estilo de los gráficos solo vale acá adentro: no cambia matplotlib para el resto del proceso
    with plt.rc_context(ESTILO_GRAFICOS):
        cuerpo = "".join(_seccion(i, ancla, titulo, pregunta, funcion(contexto))
                         for i, (ancla, _, titulo, pregunta, funcion) in enumerate(SECCIONES))
    html = ("<!doctype html><html lang='es'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>Pipeline churn — reporte</title><style>{CSS}</style></head><body>"
            f"{_menu(contexto)}<main>{_cabecera(contexto)}{_avisos(avisos or [])}{cuerpo}</main></body></html>")
    ruta = destino / "index.html"
    ruta.write_text(html, encoding="utf-8")
    return ruta
