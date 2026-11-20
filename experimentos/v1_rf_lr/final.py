"""Final de la variante 1 en 201910: hojas de árboles + LR, 6 semillas, contra el baseline.

Para cada brazo de config.FINALES (A = RF-109, B = LGBM-12) y cada semilla final:
1. ajusta el generador con sus meses y la semilla (la LR con lbfgs es determinista: la semilla
   solo cambia el generador, igual que en el baseline cambia solo LightGBM);
2. pasa a hojas los meses de la LR, ajusta ahí el one-hot y la LR con el C elegido en agosto;
3. predice 201910 con el híbrido y con el generador solo (sale gratis);
4. guarda la curva de ganancia, AUC, NE, calibración y la huella de la predicción.
Después compara contra el baseline, semilla a semilla (Δ pareado), al corte común (4.000) y
al corte de agosto del brazo.

Nada se elige mirando 201910: C, meses y cortes vienen del desarrollo (config.py y
desarrollo_metricas.csv).

Correr:     .venv/bin/python -m experimentos.v1_rf_lr.final
Verificar:  .venv/bin/python -m experimentos.v1_rf_lr.final --verificar
            (rehace la primera semilla de cada brazo y compara su huella con la guardada;
            no escribe nada)
"""
import gc
import sys
import time

import numpy as np
import pandas as pd

from comun import config, ganancia, metricas
from comun.datos import leer_meses, target_binario
from comun.huellas import huella_arreglo
from experimentos.v1_rf_lr import config as cfg
from experimentos.v1_rf_lr import hibrido

SALIDA = config.RESULTADOS / "v1_rf_lr"
SALIDA_WORK = config.WORK / "v1_rf_lr"
CORTES = ganancia.cortes_envios()


def leer_matriz(meses, uso):
    """(X float32, y, clase) de varios meses, leyendo de a uno para no tener el DataFrame
    entero y la matriz a la vez en memoria (6 meses en pandas son ~5 GB)."""
    Xs, ys, clases = [], [], []
    for m in meses:
        df = leer_meses([m], uso)
        Xs.append(hibrido.matriz(df))
        ys.append(target_binario(df))
        clases.append(df[config.CLASE].to_numpy())
        del df
        gc.collect()
    # El orden (foto_mes, numero_de_cliente) se conserva: los meses vienen en orden.
    return np.vstack(Xs), np.concatenate(ys), np.concatenate(clases)


def corte_agosto(brazo: dict) -> int:
    """El corte de agosto del brazo, leído del desarrollo (no escrito a mano)."""
    dev = pd.read_csv(SALIDA / "desarrollo_metricas.csv")
    fila = dev[(dev.reparto == brazo["reparto"]) & (dev.generador == brazo["generador"])
               & np.isclose(dev.C, brazo["C"])]
    if len(fila) != 1:
        sys.exit(f"ERROR: no encuentro el desarrollo de {brazo}")
    return int(fila.corte_agosto.iloc[0])


def ajustar_generador(nombre: str, X, y, semilla: int):
    """Devuelve (hojas(X), score(X)) del generador ajustado con `semilla`."""
    if nombre in cfg.RF_CONFIGS:
        rf = hibrido.entrenar_rf(X, y, cfg.RF_CONFIGS[nombre], semilla)
        return (lambda Z: hibrido.hojas(rf, Z)), (lambda Z: hibrido.score_rf(rf, Z))
    c = cfg.LGBM_CONFIGS[nombre]
    gb = hibrido.entrenar_lgbm(X, y, c["params"], c["rondas"], semilla)
    return (lambda Z: hibrido.hojas_lgbm(gb, Z)), (lambda Z: gb.predict(Z))


def correr_semilla(brazo: dict, datos: dict, semilla: int) -> dict:
    """Las dos predicciones de 201910 (híbrido y generador solo) de una semilla."""
    Xg, yg = datos["generador"]
    Xl, yl = datos["lr"]
    X10 = datos["test"][0]
    t = time.perf_counter()
    hojas_de, score_de = ajustar_generador(brazo["generador"], Xg, yg, semilla)
    seg_gen = time.perf_counter() - t
    t = time.perf_counter()
    Hl = hojas_de(Xl)
    cod = hibrido.ajustar_codificador(Hl)
    Xl_h = cod.transform(Hl)
    del Hl
    lr = hibrido.entrenar_lr(Xl_h, yl, brazo["C"], cfg.LR_FIJOS)
    columnas, iteraciones = Xl_h.shape[1], int(lr.n_iter_[0])
    del Xl_h
    p_hib = lr.predict_proba(cod.transform(hojas_de(X10)))[:, 1]
    p_gen = score_de(X10)
    seg_lr = time.perf_counter() - t
    print(f"  semilla {semilla}: generador {seg_gen:.0f}s, hojas + LR + predicción {seg_lr:.0f}s, "
          f"{columnas:,} columnas, {iteraciones} iteraciones", flush=True)
    return {"hibrido": p_hib, "generador solo": p_gen, "columnas": columnas,
            "iteraciones": iteraciones, "segundos": round(seg_gen + seg_lr, 1)}


def cargar_datos(brazo: dict) -> dict:
    datos = {"generador": leer_matriz(brazo["generador_meses"], "ajuste")[:2]}
    if brazo["lr_meses"] == brazo["generador_meses"]:
        datos["lr"] = datos["generador"]  # reparto "mismos": las mismas filas
    else:
        datos["lr"] = leer_matriz(brazo["lr_meses"], "ajuste")[:2]
    datos["test"] = leer_matriz([cfg.MES_TEST], "test")
    return datos


def main(verificar: bool = False) -> None:
    SALIDA_WORK.mkdir(parents=True, exist_ok=True)
    semillas = config.SEMILLAS_FINALES[:1] if verificar else config.SEMILLAS_FINALES
    baseline = (pd.read_csv(config.RESULTADOS / "baseline" / "metricas.csv")
                .query("foto_mes == @cfg.MES_TEST").set_index("semilla"))
    filas, curvas, huellas = [], [], []

    # B primero: es el rápido (si algo falla, falla antes).
    for nombre_brazo in ["B", "A"]:
        brazo = cfg.FINALES[nombre_brazo]
        corte = corte_agosto(brazo)
        cortes = np.union1d(CORTES, [cfg.CORTE_COMUN, corte])
        print(f"\nBrazo {nombre_brazo}: {brazo['generador']} hojas + LR, reparto "
              f"{brazo['reparto']}, C={brazo['C']}, corte de agosto {corte:,}", flush=True)
        datos = cargar_datos(brazo)
        y10, clase10 = datos["test"][1], datos["test"][2]
        curva_brazo = {m: pd.DataFrame({"brazo": nombre_brazo, "modelo": m,
                                        "foto_mes": cfg.MES_TEST, "envios": cortes})
                       for m in ("hibrido", "generador solo")}
        predicciones = {}

        for semilla in semillas:
            r = correr_semilla(brazo, datos, semilla)
            for modelo in ("hibrido", "generador solo"):
                p = r[modelo]
                predicciones[f"{modelo}_{semilla}"] = p
                curva = ganancia.curva_ganancia(clase10, p, cortes)
                curva_brazo[modelo][f"semilla_{semilla}"] = curva
                g = dict(zip(cortes, curva))
                huellas.append({"brazo": nombre_brazo, "modelo": modelo, "semilla": semilla,
                                "sha256_prediccion": huella_arreglo(p)})
                filas.append({
                    "brazo": nombre_brazo, "generador": brazo["generador"],
                    "reparto": brazo["reparto"], "C": brazo["C"], "modelo": modelo,
                    "semilla": semilla, **metricas.resumen(y10, p),
                    "corte_agosto": corte, "ganancia_corte_agosto": g[corte],
                    "ganancia_4000": g[cfg.CORTE_COMUN],
                    # Δ pareado: misma semilla del baseline, mismo corte.
                    "delta_4000_vs_baseline": g[cfg.CORTE_COMUN] - baseline.loc[semilla, "ganancia_4000"],
                    "delta_corte_agosto_vs_baseline_4500":
                        g[corte] - baseline.loc[semilla, "ganancia_4500"],
                    "columnas": r["columnas"] if modelo == "hibrido" else np.nan,
                    "iteraciones_lr": r["iteraciones"] if modelo == "hibrido" else np.nan,
                    "segundos": r["segundos"]})
            gc.collect()

        if not verificar:
            for modelo, c in curva_brazo.items():
                cols = [f"semilla_{s}" for s in semillas]
                c["promedio"] = c[cols].mean(axis=1)  # D8: media de las 6 ganancias
                curvas.append(c)
            # Las predicciones van a work/ (fuera de git): son filas de clientes.
            pd.DataFrame(predicciones).to_parquet(SALIDA_WORK / f"final_{nombre_brazo}_201910.parquet")
            guardar(filas, curvas, huellas)  # después de cada brazo: si algo se corta, no se pierde
        del datos
        gc.collect()

    if verificar:
        comparar_huellas(pd.DataFrame(huellas))
    else:
        resumen(pd.DataFrame(filas), baseline)


def guardar(filas, curvas, huellas) -> None:
    pd.DataFrame(filas).to_csv(SALIDA / "final_metricas.csv", index=False)
    pd.concat(curvas).to_csv(SALIDA / "final_curvas_ganancia.csv", index=False)
    pd.DataFrame(huellas).to_csv(SALIDA / "final_huellas_predicciones.csv", index=False)


def comparar_huellas(nuevas: pd.DataFrame) -> None:
    """Determinismo: la primera semilla rehecha tiene que dar los mismos bytes."""
    viejas = pd.read_csv(SALIDA / "final_huellas_predicciones.csv")
    cruce = nuevas.merge(viejas, on=["brazo", "modelo", "semilla"], suffixes=("_nueva", "_vieja"))
    distintas = cruce[cruce.sha256_prediccion_nueva != cruce.sha256_prediccion_vieja]
    print(cruce[["brazo", "modelo", "semilla"]].assign(
        igual=cruce.sha256_prediccion_nueva == cruce.sha256_prediccion_vieja).to_string(index=False))
    if len(cruce) != len(nuevas) or len(distintas):
        sys.exit("ERROR: las huellas no coinciden con la corrida guardada")
    print("Huellas idénticas a la corrida guardada: determinista.")


def resumen(t: pd.DataFrame, baseline: pd.DataFrame) -> None:
    b4000, b4500 = baseline["ganancia_4000"].mean(), baseline["ganancia_4500"].mean()
    print(f"\nBaseline 201910: {b4000/1e6:.3f}M a 4.000, {b4500/1e6:.3f}M a 4.500 "
          f"(AUC {baseline["auc"].mean():.4f}, NE {baseline["ne"].mean():.2f}, "
          f"calibración {baseline["calibracion"].mean():.2f})")
    g = t.groupby(["brazo", "generador", "modelo"])
    tabla = g.agg(ganancia_4000=("ganancia_4000", "mean"),
                  desvio_4000=("ganancia_4000", "std"),
                  delta_4000=("delta_4000_vs_baseline", "mean"),
                  gana_semillas=("delta_4000_vs_baseline", lambda d: int((d > 0).sum())),
                  corte_agosto=("corte_agosto", "first"),
                  ganancia_corte_agosto=("ganancia_corte_agosto", "mean"),
                  auc=("auc", "mean"), ne=("ne", "mean"), calibracion=("calibracion", "mean"))
    tabla["delta_4000_pct"] = 100 * tabla.delta_4000 / b4000
    pd.set_option("display.width", 200)
    print(tabla.to_string(float_format=lambda v: f"{v:,.4f}" if abs(v) < 100 else f"{v/1e6:,.3f}M"))


if __name__ == "__main__":
    main(verificar="--verificar" in sys.argv)
