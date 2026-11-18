"""Desarrollo de la variante 1: generadores × repartos de meses × grilla de C, evaluado en 201908.

Para cada reparto (config.REPARTOS) y cada generador (RF-12, RF-32, RF-109, LGBM-12):
1. ajusta el generador con sus meses;
2. evalúa el generador solo en 201908 (el brazo "árboles solos" del paper, sale gratis);
3. pasa a hojas los meses de la LR y 201908, ajusta el one-hot en los meses de la LR;
4. para cada C de la grilla ajusta la LR y la evalúa en 201908.
Guarda una fila por modelo (métricas) y su curva de ganancia en resultados/v1_rf_lr/.
También guarda el AUC de la LR en sus propios meses de ajuste: si es mucho mayor que en
agosto, la LR está sobreajustando.

Correr: .venv/bin/python -m experimentos.v1_rf_lr.desarrollo
"""
import gc
import time

import numpy as np
import pandas as pd

from comun import config, ganancia, metricas
from comun.datos import leer_meses, target_binario
from experimentos.v1_rf_lr import config as cfg
from experimentos.v1_rf_lr import hibrido

SALIDA = config.RESULTADOS / "v1_rf_lr"
CORTES = ganancia.cortes_envios()


def generadores():
    """(nombre, función que ajusta y devuelve (hojas(X), score(X))). Los rápidos primero."""
    def rf(params):
        def ajustar(X, y):
            modelo = hibrido.entrenar_rf(X, y, params, config.SEMILLA)
            return (lambda Z: hibrido.hojas(modelo, Z)), (lambda Z: hibrido.score_rf(modelo, Z))
        return ajustar

    def lgbm(c):
        def ajustar(X, y):
            modelo = hibrido.entrenar_lgbm(X, y, c["params"], c["rondas"], config.SEMILLA)
            return (lambda Z: hibrido.hojas_lgbm(modelo, Z)), (lambda Z: modelo.predict(Z))
        return ajustar

    yield "RF-12", rf(cfg.RF_CONFIGS["RF-12"])
    yield "LGBM-12", lgbm(cfg.LGBM_CONFIGS["LGBM-12"])
    yield "RF-32", rf(cfg.RF_CONFIGS["RF-32"])
    yield "RF-109", rf(cfg.RF_CONFIGS["RF-109"])


def evaluar(clase8, y8, p) -> tuple[dict, np.ndarray]:
    curva = ganancia.curva_ganancia(clase8, p, CORTES)
    envios, gan = ganancia.elegir_corte(CORTES, curva)
    return {**metricas.resumen(y8, p), "corte_agosto": envios, "ganancia_max_agosto": gan}, curva


def main() -> None:
    SALIDA.mkdir(parents=True, exist_ok=True)
    df8 = leer_meses([cfg.MES_SELECCION], "seleccion")
    X8, y8, clase8 = hibrido.matriz(df8), target_binario(df8), df8[config.CLASE].to_numpy()
    del df8
    filas, curvas = [], []

    def anotar(fila: dict, curva: np.ndarray) -> None:
        filas.append(fila)
        curvas.append(pd.DataFrame({"modelo_id": len(filas) - 1, "envios": CORTES, "ganancia": curva}))
        print({k: (round(v, 4) if isinstance(v, float) else v) for k, v in fila.items()}, flush=True)

    for reparto, meses in cfg.REPARTOS.items():
        df = leer_meses(meses["generador"], "ajuste")
        Xg, yg = hibrido.matriz(df), target_binario(df)
        del df
        if meses["lr"] == meses["generador"]:
            Xl, yl = Xg, yg  # reparto "mismos": la LR usa las mismas filas
        else:
            df = leer_meses(meses["lr"], "ajuste")
            Xl, yl = hibrido.matriz(df), target_binario(df)
            del df

        for nombre, ajustar in generadores():
            t = time.perf_counter()
            hojas_de, score_de = ajustar(Xg, yg)
            seg_gen = round(time.perf_counter() - t, 1)
            base = {"reparto": reparto, "generador": nombre}
            met, curva = evaluar(clase8, y8, score_de(X8))
            anotar({**base, "modelo": f"{nombre} solo", "C": np.nan, "segundos": seg_gen, **met}, curva)

            # One-hot aprendido en los meses de la LR; agosto se codifica con ese mismo codificador.
            Hl = hojas_de(Xl)
            cod = hibrido.ajustar_codificador(Hl)
            Xl_h, X8_h = cod.transform(Hl), cod.transform(hojas_de(X8))
            del Hl
            for C in cfg.GRILLA_C:
                t = time.perf_counter()
                lr = hibrido.entrenar_lr(Xl_h, yl, C, cfg.LR_FIJOS)
                fila = {**base, "modelo": f"{nombre} hojas + LR", "C": C,
                        "segundos": round(time.perf_counter() - t, 1),
                        "columnas": Xl_h.shape[1], "iteraciones": int(lr.n_iter_[0]),
                        "auc_meses_lr": metricas.auc(yl, lr.predict_proba(Xl_h)[:, 1])}
                met, curva = evaluar(clase8, y8, lr.predict_proba(X8_h)[:, 1])
                anotar({**fila, **met}, curva)
            del hojas_de, score_de, cod, Xl_h, X8_h
            gc.collect()
            guardar(filas, curvas)  # después de cada generador: si algo se corta, no se pierde lo hecho
        del Xg, yg, Xl, yl
        gc.collect()

    resumen(pd.DataFrame(filas))


def guardar(filas, curvas) -> None:
    pd.DataFrame(filas).rename_axis("modelo_id").to_csv(SALIDA / "desarrollo_metricas.csv")
    pd.concat(curvas).to_csv(SALIDA / "desarrollo_curvas.csv", index=False)


def resumen(t: pd.DataFrame) -> None:
    """El mejor C de cada (reparto, generador) por AUC en agosto, junto a su generador solo."""
    hib = t[t.modelo.str.endswith("+ LR")]
    mejores = hib.loc[hib.groupby(["reparto", "generador"]).auc.idxmax()]
    solos = t[t.modelo.str.endswith("solo")]
    cols = ["reparto", "modelo", "C", "auc", "auc_meses_lr", "ne", "calibracion",
            "corte_agosto", "ganancia_max_agosto"]
    print("\nBaseline (desarrollo, notebook): AUC 0.9313, 209.55M a 4.500")
    print(pd.concat([solos, mejores]).sort_values(["reparto", "generador"])[cols].to_string(index=False))


if __name__ == "__main__":
    main()
