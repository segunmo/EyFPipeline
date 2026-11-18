"""Paso 2 de la Fase A: el baseline del equipo como referencia, sin reentrenar.

Qué hace:
1. Verifica la huella SHA-256 de los 6 modelos guardados contra el manifiesto del equipo.
2. Elige el corte de envíos desde la curva de DESARROLLO de agosto (la del notebook).
3. Predice 201910 (test) y 201908 con cada modelo y comprueba que las ganancias en 201910
   a 4.000 y 4.500 envíos sean EXACTAMENTE las del manifiesto.
4. Guarda las predicciones (work/, fuera de git) y las tablas agregadas y huellas (resultados/).
5. Si ya había huellas de una corrida anterior, las compara: dos corridas tienen que coincidir.

OJO con 201908: los modelos finales se entrenaron con 201903–201908 (D4), así que sus
predicciones de agosto son in-sample. Se guardan marcadas así y NO se usan para comparar.

Correr: .venv/bin/python -m experimentos.baseline.referencia
"""
import sys
import time

import lightgbm as lgb
import numpy as np
import pandas as pd

from comun import config, ganancia, metricas
from comun.datos import leer_meses, target_binario
from comun.huellas import huella_archivo, huella_arreglo
from experimentos.baseline.curva_agosto_notebook import CURVA_201908

SALIDA_WORK = config.WORK / "baseline"
SALIDA_RESULTADOS = config.RESULTADOS / "baseline"
# Para cada mes: el uso que declara ante la guarda y si los modelos ya lo vieron al entrenar.
MESES = {201910: ("test", False), 201908: ("seleccion", True)}


def ruta_modelo(semilla: int):
    # DESVÍO D4: los modelos finales se entrenaron con 201903–201908 (ver el nombre del archivo).
    return config.MODELOS_BASELINE / f"modelo_baseline_201903_201908_seed_{semilla}.txt"


def verificar_huellas_modelos(manifiesto: pd.DataFrame) -> None:
    for semilla in config.SEMILLAS_FINALES:
        ruta = ruta_modelo(semilla)
        esperada = manifiesto.loc[ruta.name, "sha256"]
        if huella_archivo(ruta) != esperada:
            sys.exit(f"ERROR: {ruta.name} no coincide con el manifiesto")
    print(f"Huellas de los {len(config.SEMILLAS_FINALES)} modelos: OK")


def corte_desde_agosto() -> int:
    """El corte sale del máximo de la curva de desarrollo de agosto (D6), no escrito a mano."""
    cortes = np.array(list(CURVA_201908))
    envios, gan = ganancia.elegir_corte(cortes, np.array(list(CURVA_201908.values())))
    print(f"Corte elegido en 201908 (modelo de desarrollo 03–06): {envios:,} envíos, {gan/1e6:.2f}M")
    return envios


def predecir_mes(mes: int, uso: str) -> pd.DataFrame:
    """Una columna `pred_<semilla>` por modelo, más la clave y la clase."""
    df = leer_meses([mes], uso)
    salida = df[[config.MES, config.ID, config.CLASE]].copy()
    for semilla in config.SEMILLAS_FINALES:
        t = time.perf_counter()
        modelo = lgb.Booster(model_file=str(ruta_modelo(semilla)))
        # Se pasan las columnas en el orden en que se entrenó el modelo, por nombre:
        # si el parquet cambiara de orden, igual se alimentaría bien.
        salida[f"pred_{semilla}"] = modelo.predict(df[modelo.feature_name()])
        print(f"  {mes} semilla {semilla}: {time.perf_counter() - t:.1f}s")
        del modelo
    return salida


def main() -> None:
    manifiesto = pd.read_csv(config.MANIFIESTO_BASELINE).set_index("archivo")
    verificar_huellas_modelos(manifiesto)
    corte = corte_desde_agosto()
    cortes = np.union1d(ganancia.cortes_envios(), [4000, 4500, corte])

    SALIDA_WORK.mkdir(parents=True, exist_ok=True)
    SALIDA_RESULTADOS.mkdir(parents=True, exist_ok=True)
    huellas, metricas_filas, curvas = [], [], []
    errores = 0

    for mes, (uso, in_sample) in MESES.items():
        pred = predecir_mes(mes, uso)
        pred.to_parquet(SALIDA_WORK / f"predicciones_{mes}.parquet", index=False)
        y = target_binario(pred)
        curva_mes = pd.DataFrame({"foto_mes": mes, "envios": cortes})

        for semilla in config.SEMILLAS_FINALES:
            p = pred[f"pred_{semilla}"].to_numpy()
            curva = ganancia.curva_ganancia(pred[config.CLASE], p, cortes)
            curva_mes[f"semilla_{semilla}"] = curva
            g = dict(zip(cortes, curva))
            huellas.append({"foto_mes": mes, "semilla": semilla, "sha256_prediccion": huella_arreglo(p)})
            metricas_filas.append({"foto_mes": mes, "semilla": semilla, "in_sample": in_sample,
                                   **metricas.resumen(y, p), "ganancia_corte": g[corte],
                                   "ganancia_4000": g[4000], "ganancia_4500": g[4500]})
            if mes == 201910:  # el test de aceptación: tienen que dar exacto
                archivo = ruta_modelo(semilla).name
                for k in (4000, 4500):
                    esperada = manifiesto.loc[archivo, f"ganancia_201910_k{k}"]
                    if g[k] != esperada:
                        print(f"  DIFERENCIA semilla {semilla} k={k}: {g[k]:,.0f} vs {esperada:,.0f}")
                        errores += 1

        columnas = [f"semilla_{s}" for s in config.SEMILLAS_FINALES]
        curva_mes["promedio"] = curva_mes[columnas].mean(axis=1)  # D8: media de las 6 ganancias
        curvas.append(curva_mes)
        del pred

    tabla_metricas = pd.DataFrame(metricas_filas)
    tabla_huellas = pd.DataFrame(huellas)
    comparar_con_corrida_anterior(tabla_huellas)
    tabla_huellas.to_csv(SALIDA_RESULTADOS / "huellas_predicciones.csv", index=False)
    tabla_metricas.to_csv(SALIDA_RESULTADOS / "metricas.csv", index=False)
    pd.concat(curvas).to_csv(SALIDA_RESULTADOS / "curvas_ganancia.csv", index=False)

    test = tabla_metricas[tabla_metricas.foto_mes == 201910]
    print(f"\n201910 — media de las 6 semillas: {test.ganancia_4000.mean()/1e6:.3f}M a 4.000, "
          f"{test.ganancia_4500.mean()/1e6:.3f}M a 4.500 (corte de agosto: {corte:,})")
    print(tabla_metricas.groupby("foto_mes")[["auc", "ne", "calibracion"]].mean().to_string())
    if errores:
        sys.exit(f"ERROR: {errores} ganancias no reproducen el manifiesto")
    print("Las 12 ganancias de 201910 reproducen el manifiesto exactamente.")


def comparar_con_corrida_anterior(nuevas: pd.DataFrame) -> None:
    """Determinismo: si hay huellas de una corrida anterior, tienen que ser idénticas."""
    ruta = SALIDA_RESULTADOS / "huellas_predicciones.csv"
    if not ruta.exists():
        print("No hay huellas anteriores: esta corrida queda como referencia.")
        return
    viejas = pd.read_csv(ruta)
    if viejas.equals(nuevas):
        print("Huellas de predicción idénticas a la corrida anterior: determinista.")
    else:
        sys.exit("ERROR: las huellas de predicción cambiaron respecto de la corrida anterior")


if __name__ == "__main__":
    main()
