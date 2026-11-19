"""Gráficos del desarrollo de la variante 1 (201908). Lee los CSV de resultados/; no recalcula nada.

1. AUC en agosto contra C: una línea por generador (híbrido); la línea punteada del mismo color
   es el generador solo; la gris es el baseline de desarrollo del notebook.
2. Curva de ganancia en agosto: el híbrido con el mejor C de cada generador, contra el baseline.
Un panel por reparto de meses (separado / mismos), con el mismo eje y para poder comparar.

Correr: .venv/bin/python -m experimentos.v1_rf_lr.graficos_desarrollo
"""
import matplotlib

matplotlib.use("Agg")  # sin ventana: solo escribe los PNG
import matplotlib.pyplot as plt
import pandas as pd

from comun import config
from experimentos.baseline.curva_agosto_notebook import AUC_DESARROLLO_201908, CURVA_201908
from experimentos.v1_rf_lr import config as cfg

CARPETA = config.RESULTADOS / "v1_rf_lr"
# Paleta categórica validada (orden fijo, el color sigue al generador en todos los gráficos).
COLORES = {"RF-12": "#2a78d6", "LGBM-12": "#eb6834", "RF-32": "#1baf7a", "RF-109": "#eda100"}
GRIS = "#6b6a63"
TEXTO = "#2b2a26"


def rango(meses) -> str:
    """[201903, 201904, 201905] -> '201903–05'; [201906] -> '201906'."""
    return str(meses[0]) if len(meses) == 1 else f"{meses[0]}–{meses[-1] % 100:02d}"


def estilo(ax, titulo):
    ax.set_title(titulo, color=TEXTO, fontsize=11, loc="left")
    ax.grid(alpha=0.25, linewidth=0.6)
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)
    ax.tick_params(colors=TEXTO, labelsize=9)


def grafico_auc_vs_c(t: pd.DataFrame) -> None:
    fig, ejes = plt.subplots(1, 2, figsize=(12, 4.8), sharey=True)
    for ax, reparto in zip(ejes, cfg.REPARTOS):
        r = t[t.reparto == reparto]
        for gen, color in COLORES.items():
            hib = r[(r.generador == gen) & r.C.notna()].sort_values("C")
            solo = r[(r.generador == gen) & r.C.isna()]
            ax.plot(hib.C, hib.auc, color=color, linewidth=2, marker="o", markersize=5, label=f"{gen} hojas + LR")
            if len(solo):
                ax.axhline(solo.auc.iloc[0], color=color, linewidth=1.2, linestyle=":")
            ax.annotate(gen, (hib.C.iloc[-1], hib.auc.iloc[-1]), xytext=(6, 0),
                        textcoords="offset points", color=TEXTO, fontsize=8, va="center")
        ax.axhline(AUC_DESARROLLO_201908, color=GRIS, linewidth=1.5, linestyle="--", label="baseline (desarrollo)")
        ax.set_xscale("log")
        ax.set_xlabel("C de la LR (más chico = más regularización)", color=TEXTO)
        meses = cfg.REPARTOS[reparto]
        estilo(ax, f"{reparto}: generador {rango(meses['generador'])}, LR {rango(meses['lr'])}")
    ejes[0].set_ylabel("AUC en 201908", color=TEXTO)
    ejes[0].legend(fontsize=8, frameon=False, loc="lower left")
    fig.suptitle("Variante 1, desarrollo: AUC según C (punteado = generador solo)", color=TEXTO, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(CARPETA / "desarrollo_auc_vs_c.png", dpi=150)


def grafico_ganancia(t: pd.DataFrame, curvas: pd.DataFrame) -> None:
    hib = t[t.C.notna()]
    mejores = hib.loc[hib.groupby(["reparto", "generador"]).auc.idxmax()]
    fig, ejes = plt.subplots(1, 2, figsize=(12, 4.8), sharey=True)
    for ax, reparto in zip(ejes, cfg.REPARTOS):
        ax.plot(list(CURVA_201908), [g / 1e6 for g in CURVA_201908.values()], color=GRIS,
                linewidth=2, linestyle="--", label="baseline (desarrollo)")
        for _, fila in mejores[mejores.reparto == reparto].iterrows():
            c = curvas[curvas.modelo_id == fila.modelo_id]
            ax.plot(c.envios, c.ganancia / 1e6, color=COLORES[fila.generador], linewidth=2,
                    label=f"{fila.generador} + LR (C={fila.C:g})")
        ax.set_xlabel("envíos", color=TEXTO)
        estilo(ax, reparto)
    ejes[0].set_ylabel("ganancia en 201908 (millones)", color=TEXTO)
    for ax in ejes:
        ax.legend(fontsize=8, frameon=False)
    fig.suptitle("Variante 1, desarrollo: curva de ganancia con el mejor C por AUC", color=TEXTO, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(CARPETA / "desarrollo_ganancia.png", dpi=150)


def main() -> None:
    t = pd.read_csv(CARPETA / "desarrollo_metricas.csv")
    curvas = pd.read_csv(CARPETA / "desarrollo_curvas.csv")
    grafico_auc_vs_c(t)
    grafico_ganancia(t, curvas)
    print("PNG en", CARPETA.relative_to(config.RAIZ))


if __name__ == "__main__":
    main()
