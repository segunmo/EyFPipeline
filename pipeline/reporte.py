"""Reporte acumulativo: un index.html autocontenido + un CSV por tabla (ADR 0014).

Se regenera ENTERO en cada corrida desde las tablas guardadas, así es idempotente: procesar
el mismo mes dos veces da el mismo reporte. Lo que importa es qué informa y que se lea solo:

  1. Resumen: semáforo, tarjetas, todos los meses en una tabla y las alertas con su acción.
  2. Resultados por estrategia: los meses ya medidos y cada retadora contra la campeona, con su intervalo.
  3. Calidad de datos: qué variable se rompió, cuándo y qué hizo cada estrategia con ella.
  4. Tiempos: cada mes contra el límite de la consigna, y con qué archivo y modelos se procesó.
  Anexo plegado: corte, drift y reentreno, esperado contra real, tiempo por paso y definiciones.

Se explica en vivo en menos de 15 minutos: las 4 secciones llevan una conclusión y lo mínimo a la
vista; el resto va plegado.

Las reglas (umbrales, artefactos, alertas) están en reporte_metricas.py; acá solo se dibuja. Las tablas que hay que calcular las arma reporte_datos.py.
Números siempre con coma decimal y punto de miles; en el texto, BAJA+1 y BAJA+2 (en los datos, BAJA_1 y BAJA_2).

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
from matplotlib.ticker import FuncFormatter, LogFormatter, ScalarFormatter  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from comun import config  # noqa: E402
from pipeline import reporte_metricas as rm  # noqa: E402
from pipeline.config_produccion import Tiempo  # noqa: E402
from pipeline.madurar import COLUMNAS_CURVA  # noqa: E402
from pipeline.reporte_datos import PERFIL  # noqa: E402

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
    "axes.axisbelow": True, "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRILLA, "grid.linewidth": 0.6,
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
.verde.pill,.punto.verde{background:var(--verde)} .gris.pill{background:#6b6f78}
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
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(165px,100%),1fr));gap:12px;margin:4px 0 8px}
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
.alerta-accion{grid-column:1/-1;font-size:13px}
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
/* los títulos largos de columnas numéricas bajan de renglón: si no, la tabla de estrategias no entra a lo ancho */
th.num{white-space:normal;vertical-align:bottom}
.espera{color:var(--tenue);font-style:italic}
.matriz th:not(:first-child),.matriz td:not(:first-child){text-align:center}
.sana{color:#c9c8c0}
.rota{font-weight:600;background:#fbe3e3;color:#8d1f1f;border-left:2px solid #fff}
.rota.faltante{background:#e9e3fb;color:#43318f} .rota.toda_nula{background:#e1ecfa;color:#1d4f8f}
.rota.tipo_no_convertible{background:#fdeccb;color:#6f4a00} .rota.extra{background:#ececea;color:#52514e}
details.lista{border:none;background:none;margin:0} details.lista summary{padding:0;font-size:12px}
details.lista>div{margin:4px 0 2px;color:var(--tinta2);max-width:520px}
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
        return _numero(valor)
    return escape(str(valor))


def _numero(x: float) -> str:
    """1234.5 → '1.234,5'; 0.01234 → '0,0123'. Sin ceros de más y con coma decimal: tablas y ejes de los gráficos."""
    if not np.isfinite(x):
        return "—"
    if abs(x) < 1e-9:
        return "0"
    # cuatro cifras significativas: un score de 0,0005 también tiene que leerse
    decimales = max(1, 3 - int(np.floor(np.log10(abs(x)))))
    texto = f"{x:,.{decimales}f}".rstrip("0").rstrip(".")
    return texto.replace("-", "−").replace(",", "X").replace(".", ",").replace("X", ".")


def _tabla(df: pd.DataFrame, vacia: str = "sin datos", derecha=()) -> str:
    """Tabla con cabecera fija. Van a la derecha las columnas numéricas y las de `derecha` (números
    que ya vienen formateados como texto)."""
    if not len(df):
        return _vacio(vacia)
    numericas = [c in derecha or (pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c]))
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
        f"<b>{escape(a.etiqueta)}</b><div class='alerta-msg'>{escape(a.mensaje)}</div>"
        f"<div class='alerta-accion'><b>Qué hacer:</b> {escape(a.accion)}</div></div>"
        for a in df.itertuples(index=False)) + "</div>"


def _pct(x) -> str:
    return "—" if pd.isna(x) else f"{x:.1%}".replace(".", ",")


def _pct2(x) -> str:
    """Con dos decimales: la prevalencia es menor al 1 % y con uno solo no se distinguen los meses."""
    return "—" if pd.isna(x) else f"{x:.2%}".replace(".", ",")


def _dec(x, decimales: int = 3) -> str:
    """0.9543 → '0,954' (coma decimal)."""
    return "—" if pd.isna(x) else f"{x:.{decimales}f}".replace(".", ",")


def _entero(x) -> str:
    return "—" if pd.isna(x) else rm._entero(x)


def _html_col(valores) -> pd.Series:
    """Columna de HTML ya armado. dtype=object: pandas 3 la pasaría a `str` y perdería la marca de
    _Html (saldría escapada en la tabla)."""
    return pd.Series([_Html(v) for v in valores], dtype=object)


def _nombre_estrategia(nombre: str, campeona: str) -> str:
    return f"<b>{escape(nombre)}</b> (campeona)" if nombre == campeona else escape(nombre)


def _color_tiempo(segundos: float, tiempo: Tiempo) -> str:
    return COLORES["rojo" if segundos > tiempo.limite_s else "amarillo" if segundos > tiempo.margen_s else "verde"]


# --- Gráficos ----------------------------------------------------------------

def _png(fig) -> str:
    for ax in fig.axes:
        for eje in (ax.xaxis, ax.yaxis):  # solo los ejes de números: los de meses ya traen su texto
            if isinstance(eje.get_major_formatter(), (ScalarFormatter, LogFormatter)):
                eje.set_major_formatter(FuncFormatter(lambda v, _: _numero(v)))
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    return f'<figure><img alt="" src="data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}"></figure>'


def _colores(nombres, campeona: str) -> dict:
    """Color fijo por serie: primero las de la campeona, el resto por nombre (no por rango)."""
    orden = sorted({str(n) for n in nombres}, key=lambda n: (not n.startswith(campeona or "\0"), n))
    return {n: SERIES[i % len(SERIES)] for i, n in enumerate(orden)}


def _referencia(ax, valor, etiqueta, color=TENUE, afuera=False):
    """Línea horizontal de referencia con su etiqueta pegada a la línea (no en la leyenda).
    `afuera`: la etiqueta va a la derecha del gráfico (con barras, adentro quedaría tapada)."""
    ax.axhline(valor, color=color, linestyle=(0, (4, 3)), linewidth=1)
    ax.text(1.01 if afuera else 0.995, valor, etiqueta, transform=ax.get_yaxis_transform(),
            ha="left" if afuera else "right", va="center" if afuera else "bottom",
            fontsize=7, color=color)


def _franja_retroactivos(ax, meses, arriba=False) -> None:
    """Fondo gris detrás de 201911 y 201912: están en el gráfico para comparar, pero no son producción.
    `arriba`: la etiqueta va en el borde de arriba (con barras, abajo quedaría tapada)."""
    n = sum(rm.es_retroactivo(m) for m in meses)
    if n:
        ax.axvspan(-0.5, n - 0.5, color="#e4e3de", alpha=0.7, linewidth=0, zorder=0)
        ax.set_xlim(-0.5, len(meses) - 0.5)
        ax.text(n / 2 - 0.5, 0.98 if arriba else 0.02, "retroactivos", transform=ax.get_xaxis_transform(), ha="center",
                va="top" if arriba else "bottom",
                fontsize=6, color=TINTA_2)


def _lineas(ax, df, x, y, serie, titulo, lineas=None, log=False, campeona="", limites=None):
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
    _franja_retroactivos(ax, meses)
    if limites:
        ax.set_ylim(*limites)
    for etiqueta, valor in (lineas or {}).items():
        _referencia(ax, valor, etiqueta, COLORES["rojo"] if etiqueta.startswith("límite") else TENUE)
    ax.set_xticks(range(len(meses)), [str(m) for m in meses], rotation=45)
    if log:
        ax.set_yscale("symlog", linthresh=0.01)  # symlog: el PSI puede ser 0
        # los valores nunca son negativos: sin la mitad de abajo del eje, y con aire arriba
        ax.set_ylim(0, max(float(df[y].max()), *(lineas or {}).values(), 0.01) * 2)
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
# Regla: una conclusión arriba y, a la vista, como mucho una figura y una tabla. El reporte se
# explica en vivo en menos de 15 minutos: el detalle va plegado o en el anexo.

def _estado_mes(c, f) -> _Html:
    """Las alertas del mes como pastillas (o "sin alertas"); 201911–12 no pasaron por producción."""
    pastillas = " ".join(_pill(a.nivel, a.etiqueta) for a in c["alertas"].itertuples(index=False)
                         if a.foto_mes == f.foto_mes)
    if not f.cargado:
        return _Html(_pill("gris", "RETROACTIVO") + (" " + pastillas if pastillas else ""))
    return _Html(pastillas or _pill("verde", "SIN ALERTAS"))


def _suma_meses(nombre: str, g: pd.DataFrame) -> list:
    """La fila de totales de un grupo de meses, con las columnas de la tabla del resumen."""
    real = g["ganancia_real"].sum()
    return [_Html(f"<b>{nombre}</b>"), _entero(g["envios"].sum()), _Html(f"<b>{rm._millones(real)}</b>"),
            _entero(g["bajas_2"].sum()), _pct(real / g["ganancia_oraculo"].sum()) if g["ganancia_oraculo"].sum() else "—",
            _pct(real / g["ganancia_optima"].sum()) if g["ganancia_optima"].sum() else "—",
            _dec(g["auc_baja2"].mean()), "", "", "suma de los meses medidos; el AUC es el promedio"]


def _relativa(meses: pd.DataFrame) -> str:
    """Ganancia relativa de la campeona por mes, al lado de cuántas BAJA+2 había para captar."""
    g = meses[meses["medido"]]
    if g.empty:
        return ""
    etiquetas, x = [str(m) for m in g["foto_mes"]], np.arange(len(g))
    colores = [EJE if r else SERIES[0] for r in g["retroactivo"]]
    fig, axs = plt.subplots(1, 4, figsize=(13, 2.6))
    for ax, columna, titulo, formato in (
            (axs[0], "bajas_2", "BAJA+2 que había en el mes", _entero),
            (axs[1], "captacion", "A cuántas se les envió", _pct),
            (axs[2], "ganancia_relativa_oraculo", "Ganancia: % del oráculo", _pct),
            (axs[3], "ganancia_relativa_optima", "Ganancia: % de la óptima", _pct)):
        barras = ax.bar(x, g[columna], width=0.6, color=colores)
        ax.bar_label(barras, [formato(v) for v in g[columna]], fontsize=7, color=TINTA_2, padding=2)
        ax.set_xticks(x, etiquetas, rotation=45)
        ax.margins(y=0.18)
        ax.set_yticks([])
        ax.grid(False)
        ax.set_title(titulo)
    fig.tight_layout(w_pad=2)
    return ("<h3>¿Ganó poco porque falló o porque había pocas bajas?</h3>" + _png(fig)
            + _nota("Si la proporción de bajas captadas se mantiene, el modelo no falló: había menos para captar, y los "
                    "envíos son fijos, así que pesan más. <b>Oráculo</b>: enviarle solo a las BAJA+2 del mes. <b>Óptima</b>: el mejor corte posible con el "
                    "ranking del modelo. En gris, los retroactivos."))


def _resumen(c) -> str:
    totales, meses, tiempo, alertas = c["totales"], c["meses"], c["tiempo"], c["alertas"]
    if totales.empty:
        return _vacio("sin meses procesados")
    ultimo = int(totales.index.max())
    nivel = rm.semaforo(alertas, ultimo)
    segundos = float(totales[ultimo])
    uso = segundos / tiempo.limite_s
    envios = meses.loc[meses["foto_mes"] == ultimo, "envios"].iloc[0]
    medidos = meses[meses["medido"] & ~meses["retroactivo"]]  # la ganancia de producción: desde 202001
    tarjetas = []
    if len(medidos):
        u = medidos.iloc[-1]
        tarjetas += [
            dict(etiqueta="Ganancia acumulada", valor=rm._millones(medidos["ganancia_real"].sum()),
                 detalle=f"producción, {len(medidos)} meses medidos ({int(medidos['foto_mes'].iloc[0])}–"
                         f"{int(u['foto_mes'])})"),
            dict(etiqueta=f"Último medido: {int(u['foto_mes'])}", valor=rm._millones(u["ganancia_real"]),
                 detalle=f"{_pct(u['ganancia_relativa_optima'])} de la óptima, con {_entero(u['bajas_2'])} BAJA+2")]
    else:
        tarjetas.append(dict(etiqueta="Ganancia acumulada", valor="—", detalle=SIN_CLASE))
    e = c["esperado"]
    e = e[(e["foto_mes"] == ultimo) & (e["estrategia"] == c["campeona"])]
    espera = f"el modelo espera {_entero(e['bajas_esperadas_enviados'].iloc[0])} bajas ahí; " if len(e) else ""
    tarjetas += [
        dict(etiqueta=f"Envíos en {ultimo}", valor=_entero(envios),
             detalle=f"{espera}se miden al cargar {rm.sumar_meses(ultimo, 2)}"),
        dict(etiqueta=f"Variables rotas en {ultimo}", valor=str(int((c["reparaciones"]["foto_mes"] == ultimo).sum())),
             detalle="detectadas y tratadas"),
        dict(etiqueta=f"Tiempo de {ultimo}", valor=rm._mmss(segundos), barra=uso, color=_color_tiempo(segundos, tiempo),
             detalle=f"de {rm._mmss(tiempo.limite_s)} por mes")]
    hero = (f"<div class='hero {nivel}'>{_semaforo(nivel, f'{ultimo}: {nivel.upper()}')}"
            f"<div>campeona: <b>{escape(c['campeona'])}</b>, la que define a quién se le envía</div></div>")
    vista = pd.DataFrame({
        "Mes": meses["foto_mes"].astype(str),
        "Envíos": meses["envios"].map(_entero),
        "Ganancia": _html_col(rm._millones(f.ganancia_real) if f.medido
                              else f"<span class='espera'>se mide al cargar {f.se_mide_con}</span>"
                              for f in meses.itertuples(index=False)),
        "BAJA+2 del mes": meses["bajas_2"].map(_entero),
        "% del oráculo": meses["ganancia_relativa_oraculo"].map(_pct),
        "% de la óptima": meses["ganancia_relativa_optima"].map(_pct),
        "AUC BAJA+2": meses["auc_baja2"].map(_dec),
        "Var. rotas": meses["rotas"].map(_entero),
        "Tiempo": ["—" if pd.isna(s) else rm._mmss(s) for s in meses["segundos"]],
        "Estado": _html_col(_estado_mes(c, f) for f in meses.itertuples(index=False))})
    retro = meses[meses["medido"] & meses["retroactivo"]]
    sumas = [_suma_meses(nombre, g) for nombre, g in (("Producción", medidos), ("Retroactivos", retro)) if len(g)]
    if sumas:
        # dtype=object en las dos partes: si no, pandas pasa todo a `str` y _Html sale escapado
        vista = pd.concat([vista.astype(object), pd.DataFrame(sumas, columns=vista.columns, dtype=object)])
    ultimo_medido = int(medidos["foto_mes"].iloc[-1]) if len(medidos) else None
    abiertas = alertas[(alertas["foto_mes"] == ultimo)
                       | ((alertas["tipo"] == "corte") & (alertas["foto_mes"] == ultimo_medido))]
    anteriores = alertas.drop(abiertas.index)
    nota = _nota("201911 y 201912 son <b>retroactivos</b>: no hubo campaña y caen en 2019, el año con el que se "
                 "definieron los modelos y los cortes. Van aparte y no se suman.") if meses["retroactivo"].any() else ""
    return (hero + _kpis(tarjetas) + f"<h3>Todos los meses, campeona {escape(c['campeona'])}</h3>"
            + _tabla(vista, derecha=("Envíos", "Ganancia", "BAJA+2 del mes", "% del oráculo", "% de la óptima",
                                     "AUC BAJA+2", "Var. rotas", "Tiempo"))
            + nota + _relativa(meses)
            + "<h3>Alertas abiertas y qué hacer</h3>" + _alertas_html(abiertas, "Ninguna alerta")
            + (_plegable(f"Alertas de meses anteriores ({len(anteriores)})", _alertas_html(anteriores, "Ninguna"))
               if len(anteriores) else ""))


def _vista_campania(df: pd.DataFrame) -> pd.DataFrame:
    """Las columnas de una campaña, con nombres y formatos para leer (por mes o acumulado)."""
    return pd.DataFrame({
        "Envíos": df["envios"].map(_entero), "BAJA+2": df["bajas_2"].map(_entero),
        "Aciertos": df["aciertos"].map(_entero),
        "Precisión": df["precision"].map(_pct), "Bajas captadas": df["captacion"].map(_pct),
        "Lift": df["lift"].map(lambda x: _dec(x, 1)), "Ganancia": df["ganancia_real"].map(rm._millones),
        "% del oráculo": df["ganancia_relativa_oraculo"].map(_pct),
        "% de la óptima": df["ganancia_relativa_optima"].map(_pct)}, index=df.index)


def _diferencias(c) -> str:
    """Retadora − campeona por mes, con su intervalo, y el acumulado de cada una.

    Dos líneas de ganancia casi superpuestas no dejan ver quién gana: se grafica la resta.
    """
    t = c["comparacion_ic"]
    if t.empty:
        return _vacio("la comparación con la campeona aparece con el primer mes de producción medido")
    campeona, por_mes, acumulado = c["campeona"], t[t["foto_mes"] > 0], rm.leer_comparacion(t)
    meses = sorted(por_mes["foto_mes"].unique())
    retadoras = sorted(por_mes["retadora"].unique())
    colores = _colores([campeona, *retadoras], campeona)
    fig, ax = plt.subplots(figsize=(10, 2.8))
    ancho = 0.6 / max(len(retadoras), 1)
    for i, r in enumerate(retadoras):
        g = por_mes[por_mes["retadora"] == r]
        x = np.array([meses.index(m) for m in g["foto_mes"]]) + (i - (len(retadoras) - 1) / 2) * ancho
        d = g["diferencia"].to_numpy() / 1e6
        ax.errorbar(x, d, yerr=[np.maximum(d - g["ic_bajo"] / 1e6, 0), np.maximum(g["ic_alto"] / 1e6 - d, 0)], fmt="o",
                    color=colores[r], capsize=3, linewidth=1.4, label=r)
    ax.axhline(0, color=TINTA_2, linewidth=1)
    ax.set_xticks(range(len(meses)), [str(m) for m in meses])
    ax.set_xlim(-0.5, len(meses) - 0.5)
    ax.set_title(f"Ganancia de la retadora menos la de {campeona} (M)")
    ax.legend(loc="best")
    pastilla = {"gana más": ("verde", "GANA MÁS"), "gana menos": ("rojo", "GANA MENOS"),
                "no se distinguen": ("gris", "NO SE DISTINGUEN"), "faltan meses": ("gris", "FALTAN MESES")}
    vista = pd.DataFrame({
        "Retadora": acumulado["retadora"], "Diferencia": acumulado["diferencia"].map(rm._millones_signo),
        "Intervalo": [f"{rm._millones_signo(a)} a {rm._millones_signo(b)}"
                      for a, b in zip(acumulado["ic_bajo"], acumulado["ic_alto"])],
        "Envíos en común": acumulado["jaccard"].map(_pct),
        "Lectura": _html_col(_pill(*pastilla[x]) for x in acumulado["lectura"])})
    html = ("<h3>Cada retadora contra la campeona, solo producción</h3>"
            + _tabla(vista, derecha=("Diferencia", "Intervalo", "Envíos en común")) + _png(fig)
            + _nota(f"Cada punto es la diferencia del mes y la barra, su intervalo del "
                    f"{rm._porcentaje(rm.BOOTSTRAP_CONFIANZA, 0)}: si cruza el 0, la diferencia puede ser azar."))
    vista = pd.DataFrame({
        "Mes": por_mes["foto_mes"].astype(str), "Retadora": por_mes["retadora"],
        "Diferencia": por_mes["diferencia"].map(rm._millones_signo), "Desde": por_mes["ic_bajo"].map(rm._millones_signo),
        "Hasta": por_mes["ic_alto"].map(rm._millones_signo), "Envíos en común": por_mes["jaccard"].map(_pct)})
    return html + _plegable("Diferencias mes por mes", _tabla(vista, derecha=tuple(vista.columns[2:])))


def _perfil(c) -> str:
    """Para marketing: en qué se diferencian los clientes a los que se les envía (los dos últimos meses)."""
    t = c["perfil_enviados"]
    t = t[t["estrategia"] == c["campeona"]]
    if t.empty:
        return ""
    meses = sorted(t["foto_mes"].unique())[-2:]
    variables = list(dict.fromkeys(t["variable"]))
    vista = {"Mediana por cliente": [PERFIL.get(v, v) for v in variables]}
    for m in reversed(meses):
        g = t[t["foto_mes"] == m].set_index("variable").reindex(variables)
        vista[f"{m}: enviados"] = [_entero(round(x)) if pd.notna(x) else "—" for x in g["enviados"]]
        vista[f"{m}: resto"] = [_entero(round(x)) if pd.notna(x) else "—" for x in g["resto"]]
    vista = pd.DataFrame(vista)
    nota = _nota(f"«Resto» es toda la cartera a la que no se le envió. La mediana es el cliente del medio. Un guion: la "
                 f"variable llegó rota ese mes. Estrategia {escape(c['campeona'])}.")
    return _plegable("¿A quiénes se les envía? Perfil de los enviados contra el resto de la cartera",
                     nota + _tabla(vista, derecha=tuple(vista.columns[1:])))


def _resultados(c) -> str:
    maduras, campeona = c["maduras"], c["campeona"]
    if maduras.empty:
        return _vacio(f"{SIN_CLASE}: la ganancia de un mes se conoce dos meses después")
    productivas = maduras[~maduras["retroactivo"]]
    comparacion, texto = rm.acumulado_estrategias(productivas), rm.conclusion_comparacion(c["comparacion_ic"])
    html = _nota(escape(texto), "lectura") if texto else ""
    datos = maduras.assign(real=maduras["ganancia_real"] / 1e6).sort_values("foto_mes")
    comunes = datos[datos["foto_mes"].isin(rm.meses_comunes(productivas))].copy()
    comunes["acumulada"] = comunes.groupby("estrategia")["real"].cumsum()
    html += _diferencias(c)
    paneles = [dict(df=datos, x="foto_mes", y="real", serie="estrategia", titulo="Ganancia por mes (M)",
                    campeona=campeona)]
    if len(comunes):
        paneles.append(dict(df=comunes, x="foto_mes", y="acumulada", serie="estrategia",
                            titulo="Acumulada en producción (M)", campeona=campeona))
    auc = "auc_baja2" if datos["auc_baja2"].notna().any() else "auc"
    # Eje desde 0,90 (o menos): con el automático, una diferencia de 0,005 parece un abismo
    paneles.append(dict(df=datos, x="foto_mes", y=auc, serie="estrategia", campeona=campeona,
                        titulo="AUC por mes (BAJA+2)" if auc == "auc_baja2" else "AUC por mes (BAJA+1 y BAJA+2)",
                        limites=(min(0.90, float(datos[auc].min()) - 0.01), 1.0)))
    curvas = _paneles(paneles)
    derecha = ("Meses", "Envíos", "BAJA+2", "Aciertos", "Precisión", "Bajas captadas", "Lift", "Ganancia",
               "% del oráculo", "% de la óptima", "Prevalencia", "Ganancia por envío", "AUC BAJA+2",
               "AUC BAJA+1 y BAJA+2")
    if len(comparacion):
        vista = _vista_campania(comparacion)
        vista.insert(0, "Estrategia", _html_col(_nombre_estrategia(e, campeona) for e in comparacion["estrategia"]))
        vista.insert(1, "Meses", comparacion["meses"].astype(str))
        vista["AUC BAJA+2"] = comparacion["auc_baja2"].map(_dec)
        html += "<h3>Acumulado por estrategia, solo producción</h3>" + _tabla(vista, derecha=derecha)
    por_mes = rm.metricas_campania(maduras.sort_values(["foto_mes", "estrategia"]).reset_index(drop=True))
    vista = _vista_campania(por_mes)
    vista.insert(0, "Mes", por_mes["foto_mes"].astype(str))
    vista.insert(1, "Estrategia", por_mes["estrategia"])
    vista["Prevalencia"] = [_pct2(x) for x in por_mes["prevalencia"]]
    vista["Ganancia por envío"] = por_mes["ganancia_por_envio"].map(_entero)
    vista["AUC BAJA+2"] = por_mes["auc_baja2"].map(_dec)
    vista["AUC BAJA+1 y BAJA+2"] = por_mes["auc"].map(_dec)
    vista["Mes"] = [f"{m} (retroactivo)" if r else str(m) for m, r in zip(por_mes["foto_mes"], por_mes["retroactivo"])]
    return (html + _perfil(c) + _plegable("Gráficos: ganancia, acumulada y AUC", curvas)
            + _plegable("Detalle mes por mes y estrategia", _tabla(vista, derecha=derecha)))


ETIQUETA_TIPO = {"faltante": "faltó", "toda_cero": "en cero", "toda_nula": "vacía",
                 "tipo_no_convertible": "tipo", "extra": "de más"}


def _matriz_rotas(c) -> str:
    """Variable × mes, solo con las que se rompieron; las que fallaron igual comparten la fila."""
    meses = sorted(int(m) for m in c["totales"].index)
    filas = ""
    for variables, patron in rm.patrones_rotas(c["reparaciones"]):
        nombre = escape(variables[0]) if len(variables) == 1 else (
            f"<details class='lista'><summary>{len(variables)} variables</summary>"
            f"<div>{escape(', '.join(variables))}</div></details>")
        celdas = "".join(f"<td class='rota {patron[m]}'>{escape(ETIQUETA_TIPO.get(patron[m], patron[m]))}</td>"
                         if m in patron else "<td class='sana'>·</td>" for m in meses)
        filas += f"<tr><td>{nombre}</td>{celdas}</tr>"
    cabecera = "".join(f"<th>{m}</th>" for m in meses)
    return (f"<div class='tabla'><table class='matriz'><thead><tr><th>Variable</th>{cabecera}</tr></thead>"
            f"<tbody>{filas}</tbody></table></div>")


def _salud(c) -> str:
    """Los chequeos del archivo de cada mes, como semáforo."""
    s = c["salud"]
    if s.empty:
        return ""
    meses = sorted(s["foto_mes"].unique())
    filas = ""
    for chequeo, g in s.groupby("chequeo", sort=False):
        por_mes = {f.foto_mes: f for f in g.itertuples(index=False)}
        celdas = "".join(f"<td><span class='punto {por_mes[m].nivel}' title='{por_mes[m].nivel}'></span> "
                         f"{escape(por_mes[m].valor)}</td>" for m in meses)
        filas += f"<tr><td>{escape(chequeo)}</td>{celdas}</tr>"
    cabecera = "".join(f"<th>{m}</th>" for m in meses)
    ultimo = s[s["foto_mes"] == meses[-1]]
    mal = int((ultimo["nivel"] != "verde").sum())
    return (f"<h3>Salud del archivo: {meses[-1]} pasó {len(ultimo) - mal} de {len(ultimo)} chequeos</h3>"
            f"<div class='tabla'><table class='matriz'><thead><tr><th>Chequeo</th>{cabecera}</tr></thead>"
            f"<tbody>{filas}</tbody></table></div>")


ETIQUETA_TRATAMIENTO = {"estimada": "estimada", "relleno_fijo": "valor fijo", "nulo": "nulo", "sin_uso": "no la usa",
                        "nulo_como_cero": "nulo, leído como 0", "nulo_mixto": "nulo, a veces 0",
                        "descartada": "descartada"}


def _tratamiento(c) -> str:
    """Qué hizo cada estrategia con las variables rotas: resumen a la vista y la matriz completa plegada."""
    t, campeona = c["tratamiento"], c["campeona"]
    estrategias = sorted(t["estrategia"].unique(), key=lambda e: (e != campeona, e))
    r = rm.resumen_tratamiento(t, c["psi_score"])
    r = r.assign(orden=r["estrategia"].map(estrategias.index)).sort_values(["foto_mes", "orden"],
                                                                            ascending=[False, True])
    # Las que hicieron lo mismo (p. ej. dos cortes del mismo modelo) van en una sola fila
    iguales: dict[tuple, list[str]] = {}
    for f in r.itertuples(index=False):
        iguales.setdefault((f.foto_mes, tuple(f.que_hizo), _dec(f.psi_mes_anterior, 2)), []).append(f.estrategia)
    vista = pd.DataFrame({
        "Mes": [str(mes) for mes, _, _ in iguales],
        "Estrategia": _html_col("<br>".join(_nombre_estrategia(e, campeona) for e in es) for es in iguales.values()),
        "Qué hizo con las variables rotas": _html_col("<br>".join(escape(x) for x in q) for _, q, _ in iguales),
        "Cuánto se movió su score (PSI)": [p for _, _, p in iguales]})
    html = ("<h3>Qué hizo cada estrategia con ellas</h3>"
            + _tabla(vista, derecha=("Cuánto se movió su score (PSI)",))
            + _nota(f"A todas les llega la columna en nulo; la diferencia está en qué hace cada una después. El PSI compara "
                    f"su score con el del mes anterior: más de {_dec(rm.PSI_ALTO, 2)} es un cambio fuerte. Que se mueva "
                    f"menos no prueba que acierte más: eso se sabe con la clase."))
    matriz = t.pivot_table(index=["foto_mes", "columna"], columns="estrategia", values="tratamiento", aggfunc="first")
    matriz = matriz[estrategias].map(lambda x: ETIQUETA_TRATAMIENTO.get(x, x)).reset_index()
    matriz["foto_mes"] = matriz["foto_mes"].astype(str)
    html += _plegable(f"Variable por variable y estrategia ({len(matriz)})",
                      _tabla(matriz.rename(columns={"foto_mes": "Mes", "columna": "Variable"})))
    return html + _con_y_sin_roturas(c)


def _con_y_sin_roturas(c) -> str:
    """Ganancia de cada estrategia en los meses de producción medidos, con y sin variables rotas."""
    g = c["con_y_sin_roturas"]
    if g.empty:
        return ""
    vista = pd.DataFrame({
        "Meses medidos": g["grupo"], "Estrategia": g["estrategia"], "Cuántos": g["meses"].astype(str),
        "Ganancia": g["ganancia_real"].map(rm._millones), "Bajas captadas": g["captacion"].map(_pct),
        "% del oráculo": g["ganancia_relativa_oraculo"].map(_pct)})
    rotos = g.loc[g["grupo"] == rm.CON_ROTURAS, "meses"]
    n = int(rotos.max()) if len(rotos) else 0
    aviso = _nota(f"Meses medidos con variables rotas: {n}. "
                  + ("No alcanza para decir qué tratamiento resiste mejor." if n < rm.MIN_MESES_RECOMENDAR else
                     "Son pocos: es un indicio, no una prueba."))
    return _plegable("¿Cuánto ganó cada una en los meses con y sin variables rotas?",
                     aviso + _tabla(vista, derecha=("Cuántos", "Ganancia", "Bajas captadas", "% del oráculo")))


def _contagio(c) -> str:
    """Features de los meses siguientes que arrastran valores de un mes roto (lags, deltas, históricos)."""
    t = c["contagio"]
    if t.empty:
        return ""
    vista = pd.DataFrame({
        "Mes": t["foto_mes"].astype(str), "Mes roto": t["mes_roto"].astype(str), "Estrategia": t["estrategia"],
        "Columnas rotas": t["columnas_rotas"].map(_entero), "Features que las usan": t["features"].map(_entero),
        "de esas, lags y deltas": t["recientes"].map(_entero), "Peso en el modelo": t["importancia"].map(_pct2)})
    return _plegable(
        "Arrastre a los meses siguientes: features que usan valores de un mes roto",
        _nota("Un lag o un delta miran uno o dos meses atrás; los históricos (máximo, mínimo, media y pendiente), toda la "
              "historia. <b>Peso</b>: qué parte de la ganancia de los árboles viene de esas features.")
        + _tabla(vista, derecha=("Columnas rotas", "Features que las usan", "de esas, lags y deltas",
                                 "Peso en el modelo")))


def _datos(c) -> str:
    reparaciones, resumen = c["reparaciones"], c["resumen_datos"]
    total = int(resumen["variables"].max()) if len(resumen) else 0
    if len(reparaciones):
        por_mes = reparaciones.groupby("foto_mes").size()
        lista = ", ".join(f"{int(n)} en {int(m)}" for m, n in por_mes.items())
        html = _nota(f"Llegaron variables rotas en <b>{len(por_mes)} de {len(c['totales'])} meses</b>: {lista}, de "
                     f"{total} que trae el archivo. Todas se trataron y ningún mes se frenó por eso.", "lectura")
        t = rm.tratamientos(reparaciones)
        html += "<h3>Qué variable se rompió y cuándo</h3>" + _matriz_rotas(c)
        if c["tratamiento"].empty:  # no se pudieron leer los modelos: al menos, lo que hizo `reparar`
            html += "<h3>Qué se hizo con ellas</h3>" + _tabla(
                t.assign(foto_mes=t["foto_mes"].astype(str)).rename(columns={
                    "foto_mes": "Mes", "variables": "Variables", "que_llego": "Qué llegó",
                    "que_se_hizo": "Qué se hizo", "por_que": "Por qué"}))
        else:
            html += _tratamiento(c)
    else:
        html = _vacio("✓ ninguna variable llegó rota", ok=True)
    html += _salud(c) + _contagio(c)
    raras = c["roturas"][~c["roturas"]["tratada"].astype(bool)]
    if len(raras):
        vista = pd.DataFrame({
            "Mes": raras["foto_mes"].astype(str), "Variable": raras["columna"],
            "Qué pasó": raras["tipo_rotura"].map(rm.TIPOS_ROTURA), "Medida": raras["metrica"],
            "Valor": raras["valor"].map(lambda x: _dec(x, 2)), "Umbral": raras["umbral"].map(lambda x: _dec(x, 2))})
        html += _plegable(f"Otras señales, solo como aviso ({len(raras)}): no se tocó el dato",
                          _tabla(vista, derecha=("Valor", "Umbral")))
    if len(reparaciones):
        columnas = [x for x in ["foto_mes", "columna", "tipo", "detalle", "regla"] if x in reparaciones.columns]
        html += _plegable(f"Registro completo ({len(reparaciones)} variables tratadas)",
                          _tabla(reparaciones[columnas].assign(foto_mes=reparaciones["foto_mes"].astype(str)).rename(
                              columns={"foto_mes": "Mes", "columna": "Variable", "tipo": "Qué llegó",
                                       "detalle": "Detalle", "regla": "Regla aplicada"})))
    return html


def _tiempos(c) -> str:
    tiempo, t = c["tiempo"], rm.tabla_tiempos(c["corridas"], c["tiempo"])
    if t.empty:
        return _vacio("sin meses procesados")
    cumplen, peor = int(t["cumple"].sum()), t.loc[t["segundos"].idxmax()]
    html = _nota(f"<b>{cumplen} de {len(t)} meses</b> cumplen los {rm._mmss(tiempo.limite_s)} por mes. El más lento fue "
                 f"{int(peor['foto_mes'])}, con {rm._mmss(peor['segundos'])}.", "lectura")
    fig, ax = plt.subplots(figsize=(6, 2.6))
    barras = ax.bar([str(m) for m in t["foto_mes"]], t["segundos"] / 60, width=0.55,
                    color=[_color_tiempo(s, tiempo) for s in t["segundos"]])
    ax.bar_label(barras, [rm._mmss(s) for s in t["segundos"]], fontsize=7, color=TINTA_2, padding=2)
    _referencia(ax, tiempo.limite_s / 60, f"límite {tiempo.limite_s // 60} min", COLORES["rojo"], afuera=True)
    _referencia(ax, tiempo.margen_s / 60, f"margen {tiempo.margen_s // 60} min", afuera=True)
    ax.set_ylim(0, max(tiempo.limite_s, t["segundos"].max()) / 60 * 1.12)
    ax.set_title("Minutos por mes")
    vista = pd.DataFrame({
        "Mes": t["foto_mes"].astype(str),
        "Tiempo": [f"{rm._mmss(s)} de {rm._mmss(tiempo.limite_s)}" for s in t["segundos"]],
        "¿Cumple?": _html_col(_pill("verde", "CUMPLE") if x else _pill("rojo", "NO CUMPLE") for x in t["cumple"]),
        "Paso más lento": t["paso_mas_lento"]})
    crece = ""
    features = c["corridas"][c["corridas"]["paso"] == "features"].groupby("foto_mes")["segundos"].last()
    if len(features) > 1 and features.iloc[-1] > features.iloc[0]:
        crece = _nota(f"<code>features</code> pasó de {rm._mmss(features.iloc[0])} a {rm._mmss(features.iloc[-1])} porque "
                      f"cada mes vuelve a calcular los históricos de cada cliente desde 201901: hay un mes más de historia y "
                      f"más clientes. Los tiempos dependen de la máquina que procesó el mes, y no queda registrada: no "
                      f"mezclar los de la nube con los de una notebook.")
    return html + _grilla(_png(fig), _tabla(vista)) + crece + _corridas(c)


def _corridas(c) -> str:
    """Trazabilidad: con qué archivo y qué modelos se procesó cada mes, y cuáles fallaron."""
    d = c["detalle_corridas"]
    if d.empty:
        return ""
    archivo = {f.foto_mes: f for f in c["archivo"].itertuples(index=False)}
    pastilla = {"ok": ("verde", "OK"), "fallido": ("rojo", "FALLÓ"), "en_curso": ("amarillo", "A MEDIAS")}
    estado = [_pill(*pastilla.get(f.estado, ("gris", f.estado.upper())))
              + (" " + _pill("gris", "REPROCESADO") if f.corridas_ok > 1 else "") for f in d.itertuples(index=False)]
    huellas = [getattr(archivo.get(m), "huella_entrada", None) for m in d["foto_mes"]]
    vista = pd.DataFrame({
        "Mes": d["foto_mes"].astype(str), "Estado": _html_col(estado),
        "Tiempo": [rm._mmss(c["totales"][m]) if m in c["totales"].index else "—" for m in d["foto_mes"]],
        "Filas leídas": [_entero(getattr(archivo.get(m), "filas", np.nan)) for m in d["foto_mes"]],
        "Huella del archivo": [h[:12] if isinstance(h, str) else "—" for h in huellas],
        "Modelos": [x if isinstance(x, str) else "—" for x in d["modelos"]]})
    if (d["detalle"] != "").any():
        vista["Detalle"] = d["detalle"]
    return ("<h3>Corridas</h3>" + _tabla(vista, derecha=("Tiempo", "Filas leídas"))
            + _nota("La <b>huella</b> (sha256) identifica el archivo exacto que se procesó: si el origen manda otra versión, "
                    "cambia. Completa en <code>archivo.csv</code>."))


# --- Anexo: cerrado, se abre si preguntan --------------------------------------

def _corte(c) -> str:
    maduras, curvas, campeona = c["maduras"], c["curvas"], c["campeona"]
    if maduras.empty:
        return _vacio(SIN_CLASE)
    perdida = rm.perdida_corte(maduras)
    camp = perdida[(perdida["estrategia"] == campeona) & ~perdida["retroactivo"]]
    html = _nota("El óptimo es la cantidad de envíos que más hubiera ganado. Se conoce recién con la clase: sirve para "
                 "medir la regla de corte, no para decidir los envíos de un mes.")
    if len(camp):
        peor = camp.loc[camp["gap_ganancia"].idxmax()]
        html += _nota(f"Por el corte, <b>{escape(campeona)}</b> dejó de ganar en producción "
                      f"<b>{rm._millones(camp['gap_ganancia'].sum())}</b> en {len(camp)} meses "
                      f"({_pct(camp['gap_ganancia'].sum() / camp['ganancia_optima'].sum())} de la óptima). "
                      f"El peor mes es {int(peor['foto_mes'])}: {rm._millones(peor['gap_ganancia'])}, por "
                      f"{_entero(abs(peor['gap_envios']))} envíos de "
                      f"{'más' if peor['gap_envios'] > 0 else 'menos'}.", "lectura")
    if len(curvas):
        html += _curvas(maduras, curvas, campeona) + _nota(
            "Curva de ganancia por mes. ● = lo que envió cada estrategia; ★ = su óptimo.")
    else:
        html += _vacio("sin curvas: los meses procesados antes de guardarlas no las tienen")
    vista = pd.DataFrame({
        "Mes": perdida["foto_mes"].astype(str), "Estrategia": perdida["estrategia"],
        "Envíos": perdida["envios"].map(_entero), "Óptimo": perdida["envios_optimo"].map(_entero),
        "Ganancia": perdida["ganancia_real"].map(rm._millones), "Óptima": perdida["ganancia_optima"].map(rm._millones),
        "Pérdida": perdida["gap_ganancia"].map(rm._millones), "% perdido": perdida["gap_pct"].map(_pct),
        "Lectura": perdida["lectura"]})
    return html + "<h3>Pérdida por el corte</h3>" + _tabla(
        vista, derecha=("Envíos", "Óptimo", "Ganancia", "Óptima", "Pérdida", "% perdido"))


def _curvas(maduras, curvas, campeona, por_fila=4) -> str:
    """Un panel por mes, de a 4 por fila: con 9 meses en una sola fila no se leía nada."""
    meses = sorted(curvas["foto_mes"].unique())
    colores = _colores(curvas["estrategia"].unique(), campeona)
    filas = -(-len(meses) // por_fila)
    fig, axs = plt.subplots(filas, por_fila, figsize=(3.2 * por_fila, 2.6 * filas), squeeze=False, sharey=True)
    for ax, mes in zip(axs.flat, meses):
        for estrategia, g in curvas[curvas["foto_mes"] == mes].groupby("estrategia"):
            color = colores[str(estrategia)]
            ax.plot(g["envios"], g["ganancia"] / 1e6, label=estrategia, color=color)
            m = maduras[(maduras["foto_mes"] == mes) & (maduras["estrategia"] == estrategia)]
            ax.scatter(m["envios_optimo"], m["ganancia_optima"] / 1e6, marker="*", s=110,
                       color=color, edgecolor="white", linewidth=0.8, zorder=3)
            ax.scatter(m["envios"], m["ganancia_real"] / 1e6, marker="o", s=34,
                       color=color, edgecolor="white", linewidth=0.8, zorder=3)
        ax.set_title(str(mes))
        ax.tick_params(labelbottom=True)
    for ax in axs.flat[len(meses):]:
        ax.set_visible(False)
    for ax in axs[:, 0]:
        ax.set_ylabel("ganancia (M)")
    if len(colores) > 1:
        axs[0][0].legend(loc="lower left")
    fig.tight_layout(w_pad=1.5)
    return _png(fig)


def _drift(c) -> str:
    d = c["drift_marcado"]
    s = c["senales"]
    html = _nota(escape(rm.lectura_reentreno(s)), "lectura")
    if len(s):
        html += _tabla(pd.DataFrame({
            "Señal": s["senal"], "Mes": s["foto_mes"].astype(str),
            "Estado": _html_col(_pill("amarillo", "ENCENDIDA") if a else _pill("verde", "APAGADA") for a in s["activa"]),
            "Detalle": s["detalle"]}))
        html += _nota("El AUC solo alcanza para evaluar un reentreno, porque dice que el modelo ordena peor. Las otras dos "
                      "son indirectas: tienen que encenderse juntas. Los meses con muchas variables rotas no cuentan.")
    if d.empty:
        return html + _vacio("sin datos")
    html += _nota(f"El PSI mide cuánto cambió la distribución de una variable; más de {_dec(rm.PSI_ALTO, 2)} es un cambio "
                  f"fuerte. Se compara con {'los meses de ajuste del modelo' if 'ajuste' in set(d['contra']) else '201912'} "
                  f"y con el mes anterior. No están las variables reparadas (cambió el dato, no los clientes) ni las fechas "
                  f"de las tarjetas (cambian con el calendario). Van primero las que más importan: <b>prioridad</b> = PSI × "
                  f"peso en la campeona. <b>Ya venía alta</b>: en la mitad o más de los meses previos; no se alerta.")
    real = d[~d["artefacto"]]
    if len(real):
        base = real[real["contra"] != "mes_anterior"]
        orden = "prioridad" if real["prioridad"].notna().any() else "psi"
        criticas = base.groupby("variable")[orden].max().sort_values(ascending=False).head(6).index
        if len(criticas):
            html += _grafico(base[base["variable"].isin(criticas)], "foto_mes", "psi", "variable",
                             f"PSI de las {len(criticas)} variables con más prioridad, contra "
                             f"{'los meses de ajuste' if (base['contra'] == 'ajuste').any() else '201912'} (escala log)",
                             {f"PSI {_dec(rm.PSI_ALTO, 2)}": rm.PSI_ALTO}, log=True, ancho=9)
        # una fila por variable y mes, con sus dos comparaciones
        t = real.pivot_table(index=["foto_mes", "variable"], columns="contra", values="psi", aggfunc="max")
        t = t.join(real.groupby(["foto_mes", "variable"])[[orden, "importancia"]].max()
                   .rename(columns={"psi": "orden", "prioridad": "orden"}))
        t = t.join(real.groupby(["foto_mes", "variable"])[["recurrente", "rotura_parcial"]].max()).reset_index()
        top = t.sort_values(["foto_mes", "orden"], ascending=[False, False]).groupby("foto_mes").head(10)
        nombres = {x: {"ajuste": "PSI contra el ajuste", "mes_anterior": "PSI contra el mes anterior"}.get(
            x, f"PSI contra {x}") for x in real["contra"].unique()}
        for mes, g in top.groupby("foto_mes", sort=False):
            vista = pd.DataFrame({"Variable": g["variable"]} | {n: g[x].map(lambda v: _dec(v, 2))
                                                                for x, n in nombres.items()})
            vista["Peso en la campeona"] = g["importancia"].map(_pct)
            vista["Prioridad"] = g["orden"].map(lambda v: _dec(v, 4))
            vista["Lectura"] = np.where(g["rotura_parcial"], "posible rotura parcial",
                                        np.where(g["recurrente"], "ya venía alta", ""))
            html += _plegable(f"Las 10 con más prioridad en {mes}",
                              _tabla(vista, derecha=(*nombres.values(), "Peso en la campeona", "Prioridad")))
    return html


def _esperado(c) -> str:
    """Bajas esperadas contra reales: un control de calibración. La ganancia esperada va en la tabla."""
    e = c["esperado"]
    if e.empty:
        return ""
    campeona = c["campeona"]
    g = e[e["estrategia"] == campeona].sort_values("foto_mes")
    html = "<h3>Lo que el modelo esperaba y lo que pasó</h3>"
    medidos = g[g["bajas_reales"].notna()]
    if len(medidos):
        u = medidos.iloc[-1]
        html += _nota(f"En {int(u['foto_mes'])}, <b>{escape(campeona)}</b> esperaba {_entero(u['bajas_esperadas'])} bajas "
                      f"(BAJA+1 o BAJA+2) en toda la cartera y hubo {_entero(u['bajas_reales'])}.", "lectura")
    html += _nota("La probabilidad del modelo es de <b>BAJA+1 o BAJA+2</b>, no solo de BAJA+2, la única que paga. Por eso la "
                  "ganancia esperada queda siempre muy arriba de la real: no es un pronóstico de plata, sirve para comparar "
                  "un mes con otro apenas se puntúa.")
    if len(g):
        x = np.arange(len(g))
        fig, ax = plt.subplots(figsize=(8, 2.8))
        ax.bar(x - 0.2, g["bajas_esperadas"], width=0.38, color=SERIES[0], label="esperadas")
        ax.bar(x + 0.2, g["bajas_reales"].astype(float), width=0.38, color=SERIES[1], label="reales")
        _franja_retroactivos(ax, list(g["foto_mes"]), arriba=True)
        ax.set_xticks(x, [str(m) for m in g["foto_mes"]], rotation=45)
        ax.set_title(f"Bajas (BAJA+1 o BAJA+2) de toda la cartera, {campeona}")
        ax.margins(y=0.25)
        ax.legend(loc="upper right", ncols=2)
        html += _png(fig)
    e = e.sort_values(["foto_mes", "estrategia"])
    psi = {(f.foto_mes, f.estrategia): f for f in c["psi_score"].itertuples(index=False)}
    claves = list(zip(e["foto_mes"], e["estrategia"]))
    vista = pd.DataFrame({
        "Mes": e["foto_mes"].astype(str), "Estrategia": e["estrategia"],
        "Bajas esperadas": e["bajas_esperadas"].map(_entero), "Bajas reales": e["bajas_reales"].map(_entero),
        "Desvío": e["desvio_bajas"].map(lambda v: "—" if pd.isna(v) else rm._signo(v)),
        "Esperadas en los enviados": e["bajas_esperadas_enviados"].map(_entero),
        "Reales en los enviados": e["bajas_reales_enviados"].map(_entero),
        "de esas, BAJA+2": e["bajas_2_enviados"].map(_entero),
        "Ganancia esperada": e["ganancia_esperada"].map(rm._millones),
        "Ganancia real": ["—" if pd.isna(v) else rm._millones(v) for v in e["ganancia_real"]],
        "PSI del score, mes anterior": [_dec(getattr(psi.get(k), "psi_mes_anterior", np.nan)) for k in claves],
        "PSI del score, 201911–12": [_dec(getattr(psi.get(k), "psi_referencia", np.nan)) for k in claves]})
    return html + _plegable("Todas las estrategias, mes por mes", _tabla(vista, derecha=tuple(vista.columns[2:])))


def _scores(c) -> str:
    scores, campeona = c["scores"], c["campeona"]
    if scores.empty:
        return _vacio("sin datos")
    html = _nota("Sirve antes de conocer la clase: si la distribución del score salta de un mes a otro, hay que mirar "
                 "primero Calidad de datos.") + _esperado(c) + "<h3>Distribución del score</h3>"
    html += _paneles([dict(df=scores, x="foto_mes", y=q, serie="estrategia", titulo=f"{q} de la probabilidad",
                           campeona=campeona) for q in ("p50", "p90", "p99")])
    solapamiento = c["solapamiento"]
    if len(solapamiento):
        jac = rm.lectura_jaccard(solapamiento)
        jac["par"] = jac["estrategia_a"] + " vs " + jac["estrategia_b"]
        html += ("<h3>¿Las estrategias eligen a los mismos clientes? (Jaccard)</h3>"
                 + _grilla(_grafico(jac, "foto_mes", "jaccard_top", "par", "Clientes enviados en común",
                                    {f"redundantes ≥ {_numero(rm.JACCARD_REDUNDANTE)}": rm.JACCARD_REDUNDANTE}, ancho=6),
                           _tabla(pd.DataFrame({"Mes": jac["foto_mes"].astype(str), "Estrategias": jac["par"],
                                                "En común": jac["jaccard_top"].map(_pct), "Lectura": jac["lectura"]}),
                                  derecha=("En común",))))
    return html


def _pasos(c) -> str:
    corridas, tiempo = c["corridas"], c["tiempo"]
    pasos = corridas[corridas["paso"] != "total"]
    if pasos.empty:
        return _vacio("sin datos")
    piv = pasos.pivot_table(index="foto_mes", columns="paso", values="segundos", aggfunc="last")
    piv = piv.map(lambda v: _dec(v, 1)).reset_index()
    html = _tabla(piv.assign(foto_mes=piv["foto_mes"].astype(str)).rename(columns={"foto_mes": "Mes"}),
                  derecha=tuple(x for x in piv.columns if x != "foto_mes"))
    tendencia = rm.tendencia_pasos(corridas, tiempo.limite_s)
    if len(tendencia):
        html += ("<h3>Tendencia por paso</h3>"
                 + _nota("<b>Meses hasta el límite</b>: si solo ese paso siguiera creciendo así, en cuántos meses se "
                         "comería el tiempo que queda hasta el límite (0: el total ya lo superó).")
                 + _tabla(pd.DataFrame({
                     "Paso": tendencia["paso"], "Último mes (s)": tendencia["ultimo_s"].map(lambda v: _dec(v, 1)),
                     "Crece por mes (s)": tendencia["pendiente_s_mes"].map(lambda v: _dec(v, 1)),
                     "Meses hasta el límite": ["no crece" if np.isinf(v) else _dec(v, 1)
                                               for v in tendencia["meses_hasta_limite"]]}),
                     derecha=("Último mes (s)", "Crece por mes (s)", "Meses hasta el límite")))
    return html + _nota("En segundos. El paso <code>reporte</code> del último mes no figura: se mide después de armar "
                        "este reporte.")


def _definiciones(c) -> str:
    filas = [
        ("BAJA+2", "el cliente está el mes que viene y al otro ya no. Es a quien hay que retener"),
        ("BAJA+1", "el cliente ya no está el mes que viene: se fue antes de poder retenerlo"),
        ("Cuándo se mide", "la clase de un mes se conoce dos meses después: 202005 se mide al cargar 202007"),
        ("Ganancia", f"+{_entero(config.GANANCIA_ACIERTO)} por cada envío a un BAJA+2 y "
                     f"−{_entero(config.COSTO_ESTIMULO)} por cada envío a otro cliente"),
        ("Precisión", "de los enviados, qué parte eran BAJA+2"),
        ("Bajas captadas", "de todos los BAJA+2 del mes, a qué parte se le envió"),
        ("Lift", "cuántas veces mejor que enviarle a la misma cantidad de clientes elegidos al azar"),
        ("BAJA+2 del mes y prevalencia", "cuántas había para captar, y qué parte de los clientes eran"),
        ("% del oráculo", "ganancia / (BAJA+2 del mes × " + _entero(config.GANANCIA_ACIERTO) + "): contra enviarles solo "
                          "a ellas. Permite comparar meses con muchas y con pocas bajas"),
        ("% de la óptima", "ganancia / la máxima que daba el ranking de esa estrategia con el mejor corte"),
        ("AUC BAJA+2", "qué tan bien ordena el modelo a las BAJA+2, las que paga la campaña, sin importar el corte "
                       "(1 es perfecto; 0,5 es azar). Es la principal"),
        ("AUC BAJA+1 y BAJA+2", "la misma medida con los positivos del entrenamiento. Es secundaria: suele dar más alta"),
        ("Bajas esperadas", "la suma de las probabilidades del modelo. Cuenta BAJA+1 y BAJA+2: se compara con las dos"),
        ("Ganancia esperada", "la que daría si cada baja esperada entre los enviados fuera BAJA+2. Siempre queda arriba de "
                              "la real; sirve para comparar meses antes de tener la clase"),
        ("PSI", "cuánto cambió una distribución entre dos momentos: menos de 0,1 es estable y más de "
                f"{_dec(rm.PSI_ALTO, 2)}, un cambio fuerte"),
        ("Prioridad (drift)", "PSI × peso de la variable en la campeona: primero, lo que cambió y además importa"),
        ("Peso", "qué parte de la ganancia de los árboles viene de las features de esa variable (suma 100 %)"),
        ("Intervalo de la diferencia", f"se vuelven a sortear los clientes de cada mes {_entero(rm.BOOTSTRAP_B)} veces "
                                       f"(bootstrap pareado) y se mira entre qué valores queda la diferencia el "
                                       f"{rm._porcentaje(rm.BOOTSTRAP_CONFIANZA, 0)} de las veces. No incluye el azar de "
                                       f"entrenar otro modelo"),
        ("Envíos en común (Jaccard)", "clientes que eligen las dos estrategias / clientes que elige al menos una"),
        *((f"Variable rota: {ETIQUETA_TRATAMIENTO[t]}", f"la estrategia {texto}")
          for t, texto in rm.TRATAMIENTOS.items()),
        ("Posible rotura parcial", "una variable que cambió fuerte el mismo mes en que otras de su familia llegaron rotas. "
                                   "Solo se avisa: el dato no se toca"),
        ("Arrastre", "features de un mes sano que usan valores de un mes roto anterior (lags, deltas e históricos)"),
        ("Campeona", "la estrategia que define output/churn_<mes>.csv. Las demás corren en paralelo para comparar"),
        ("Retroactivo", "201911 y 201912: los modelos no los vieron y se puntuaron aparte, para tener más meses "
                        "medidos. No hubo envíos reales, ni tiempo, ni reparaciones")]
    html = _tabla(pd.DataFrame(filas, columns=["Término", "Qué es"]))
    if "modulo" in c["estrategias"].columns:
        html += "<h3>Estrategias activas (produccion.yaml)</h3>" + _tabla(
            c["estrategias"].assign(corte=c["estrategias"]["corte"].map(rm.corte_legible)).rename(columns={
                "estrategia": "Estrategia", "campeona": "¿Campeona?", "modulo": "Módulo", "modelos": "Modelos",
                "parametros": "Parámetros", "corte": "A quiénes les envía"}))
    return html


ANEXO = [("A", "corte", "Corte de envíos: curvas de ganancia y pérdida contra el óptimo", _corte),
         ("B", "drift", "Drift: ¿cambiaron los clientes? ¿hay que reentrenar?", _drift),
         ("C", "scores", "Antes de conocer la clase: esperado contra real, scores y coincidencia", _scores),
         ("D", "pasos", "Tiempo de cada paso y tendencia", _pasos),
         ("E", "definiciones", "Definiciones y estrategias activas", _definiciones)]


def _anexo(c) -> str:
    return "".join(f"<details id='{ancla}' class='anexo'><summary>{letra}. {titulo}</summary>"
                   f"<div>{funcion(c)}</div></details>" for letra, ancla, titulo, funcion in ANEXO)


# (número, id del ancla, título, qué pregunta responde, función)
SECCIONES = [
    ("1", "resumen", "Resumen", "¿Cómo venimos y qué hay que mirar?", _resumen),
    ("2", "resultados", "Resultados por estrategia", "¿Alguna retadora le gana a la campeona?", _resultados),
    ("3", "datos", "Calidad de datos", "¿Qué llegó roto y qué hizo cada estrategia?", _datos),
    ("4", "tiempos", "Tiempos", "¿Cada mes se procesa dentro del límite, y con qué?", _tiempos),
    ("+", "anexo", "Anexo", "El detalle, para cuando haga falta", _anexo),
]


def _seccion(numero: str, ancla: str, titulo: str, pregunta: str, cuerpo: str) -> str:
    return (f"<section id='{ancla}'><div class='sec-cab'><div class='sec-num'>{numero}</div>"
            f"<div><h2>{titulo}</h2><p>{pregunta}</p></div></div>{cuerpo}</section>")


def _menu(c) -> str:
    totales, alertas = c["totales"], c["alertas"]
    links = "".join(f"<li><a href='#{a}'><span>{n}</span>{titulo}</a></li>" for n, a, titulo, *_ in SECCIONES)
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
        n_maduros = maduras.loc[~maduras["retroactivo"], "foto_mes"].nunique()
        n_retro = maduras.loc[maduras["retroactivo"], "foto_mes"].nunique()
        detalle = (f"Último mes procesado: <b>{int(totales.index.max())}</b> · {len(totales)} meses cargados · "
                   f"{n_maduros} con la ganancia ya medida" + (f" · {n_retro} retroactivos aparte" if n_retro else ""))
    return f"<header class='pagina'><h1>Pipeline churn — reporte acumulativo</h1><p>{detalle}</p></header>"


def _avisos(avisos: list[str]) -> str:
    """Lo que está pendiente de decidir (por ejemplo, un corte provisorio): va arriba de todo."""
    if not avisos:
        return ""
    items = "".join(f"<li>{escape(a)}</li>" for a in avisos)
    return f"<div class='pendiente'><b>PENDIENTE</b><ul>{items}</ul></div>"


def _no_disponible(c) -> str:
    """Las tablas del reporte que no se pudieron calcular. El mes es válido igual: su salida no depende de esto."""
    t = c["no_disponible"]
    if t.empty:
        return ""
    items = "".join(f"<li><b>{escape(f.tabla)}</b>: {escape(str(f.motivo))}</li>" for f in t.itertuples(index=False))
    return (f"<div class='pendiente'><b>NO DISPONIBLE</b> en este reporte (los envíos del mes son válidos igual)"
            f"<ul>{items}</ul></div>")


# --- Entrada -----------------------------------------------------------------

def _campeona(tablas: dict) -> str:
    """La estrategia que define la salida. Si el orquestador no la pasa, la primera por nombre."""
    estrategias = tablas.get("estrategias")
    if estrategias is not None and estrategias["campeona"].any():
        return str(estrategias.loc[estrategias["campeona"], "estrategia"].iloc[0])
    nombres = sorted(set(tablas["scores"].get("estrategia", [])) | set(tablas["maduras"].get("estrategia", [])))
    return nombres[0] if nombres else ""


# Las tablas de reporte_datos.py: si alguna no se pudo calcular, va vacía y su parte del reporte no aparece
OPCIONALES = {
    "archivo": ["foto_mes"], "saltos": ["foto_mes", "columna", "tipo_rotura", "metrica", "valor", "umbral"],
    "tratamiento": ["foto_mes", "estrategia", "columna", "tratamiento"], "contagio": ["foto_mes", "estrategia"],
    "psi_score": ["foto_mes", "estrategia", "psi_mes_anterior", "psi_referencia"],
    "drift_ajuste": ["foto_mes", "contra", "variable", "psi"], "importancia": ["estrategia", "variable", "importancia"],
    "esperado": ["foto_mes", "estrategia"],
    "comparacion_ic": ["foto_mes", "retadora", "campeona", "diferencia", "ic_bajo", "ic_alto", "jaccard", "meses"],
    "perfil_enviados": ["foto_mes", "estrategia", "variable", "enviados", "resto"],
    "detalle_corridas": ["foto_mes", "estado", "corridas_ok", "modelos", "detalle"],
    "no_disponible": ["tabla", "motivo"],
}


def generar_reporte(tablas: dict[str, pd.DataFrame], destino: Path, tiempo: Tiempo,
                    avisos: list[str] | None = None) -> Path:
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    tablas = tablas | {"maduras": rm.normalizar(tablas["maduras"])}
    corridas, reparaciones, maduras = tablas["corridas"], tablas["reparaciones"], tablas["maduras"]
    campeona = _campeona(tablas)
    tablas = {n: pd.DataFrame(columns=cols) for n, cols in OPCIONALES.items()} | tablas
    drift = rm.preparar_drift(tablas["drift"], tablas["drift_ajuste"], tablas["importancia"], campeona)
    drift_marcado = rm.marcar_parciales(
        rm.marcar_recurrentes(rm.marcar_artefactos(drift, reparaciones)), reparaciones)
    senales = rm.senales_reentreno(maduras, reparaciones, campeona, tablas["psi_score"], tablas["esperado"])
    alertas = rm.alertas(corridas, reparaciones, drift_marcado, tablas["scores"], maduras, campeona, tiempo,
                         tablas["contagio"], senales)
    roturas = rm.roturas(reparaciones, drift_marcado, tablas["saltos"])
    derivadas = {"alertas": alertas, "drift_marcado": drift_marcado, "roturas": roturas,
                 "senales_reentreno": senales, "salud_archivo": rm.salud_archivo(tablas["archivo"], roturas),
                 "con_y_sin_roturas": rm.con_y_sin_roturas(maduras, reparaciones)}
    contexto = {
        "tiempo": tiempo, "campeona": campeona, "alertas": alertas, "corridas": corridas,
        "totales": corridas[corridas["paso"] == "total"].groupby("foto_mes")["segundos"].last(),
        "reparaciones": reparaciones, "drift_marcado": drift_marcado,
        "resumen_datos": rm.resumen_datos(reparaciones, tablas["drift"]),
        "estrategias": tablas.get("estrategias", pd.DataFrame()),
        "scores": tablas["scores"], "solapamiento": tablas["solapamiento"], "maduras": maduras,
        "curvas": tablas.get("curvas", pd.DataFrame(columns=COLUMNAS_CURVA)),
        "senales": senales, "roturas": roturas, "salud": derivadas["salud_archivo"], "con_y_sin_roturas": derivadas["con_y_sin_roturas"],
    } | {n: tablas[n] for n in OPCIONALES}
    contexto["meses"] = rm.tabla_meses(contexto["totales"], tablas["scores"], maduras, reparaciones, campeona)
    # Las tablas que llegan y las derivadas, como CSV al lado (para quien quiera mirarlas en Excel)
    for nombre, df in (tablas | derivadas).items():
        df.to_csv(destino / f"{nombre}.csv", index=False)
    # El estilo de los gráficos solo vale acá adentro: no cambia matplotlib para el resto del proceso
    with plt.rc_context(ESTILO_GRAFICOS):
        cuerpo = "".join(_seccion(numero, ancla, titulo, pregunta, funcion(contexto))
                         for numero, ancla, titulo, pregunta, funcion in SECCIONES)
    html = ("<!doctype html><html lang='es'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>Pipeline churn — reporte</title><style>{CSS}</style></head><body>"
            f"{_menu(contexto)}<main>{_cabecera(contexto)}{_avisos(avisos or [])}{_no_disponible(contexto)}{cuerpo}</main></body></html>")
    ruta = destino / "index.html"
    ruta.write_text(html, encoding="utf-8")
    return ruta
