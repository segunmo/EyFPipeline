"""Etapa `optuna_multiclase` (T8): busca con Optuna los hiperparámetros y la forma de entrenar de la
multiclase (`mc_9s`, ADR 0026). Diseño: docs/superpowers/specs/2026-12-08-t8-optuna-multiclase-design.md.

Por qué: la multiclase usa los hiperparámetros del base binario (los eligió el Optuna de Pedro para
otra tarea) y el peso de las BAJA_1 (0,5) y la fracción de CONTINUA (20 %) se copiaron de Emmanuel
Valdez sin probar otros valores. Acá se buscan los ocho juntos.

Cómo (el enfoque C del diseño):
1. Búsqueda: cada trial entrena UNA vez (semilla SEMILLA_BUSQUEDA) con 201903–08 y corta cuando la
   ganancia en 201909 deja de mejorar (corte temprano de LightGBM). El trial 0 es la receta de hoy.
2. Desempate: con una sola semilla el ruido es de ±3 M por mes, así que el mejor trial puede ser
   el que tuvo suerte. Los N_DESEMPATE mejores (más el trial 0) se re-entrenan con otras 3
   semillas y gana el mejor promedio de los 3 modelos en 201909.
3. Límite de tiempo: cada trial mide cuánto tarda su modelo en puntuar 201909 y lo divide por lo
   que tarda un modelo de mc_lgbm@v1 en la MISMA VM. Si pasa de LIMITE_TIEMPO, Optuna lo trata
   como una restricción incumplida y no va al desempate: un modelo más grande haría `puntuar`
   más lento en producción (ADR 0018).
201910 NO entra a esta etapa: queda limpio para la comparación final con `comparar_2019`.

Salida en <datos>/fabrica/optuna_multiclase/: estudio.db (Optuna, se sube después de cada trial:
un corte del spot no pierde nada), trials.csv, desempate/ y resumen.json, con la receta ganadora
lista para copiar a referencia/recetas_2019.json (a mano, con commit: la etapa no toca el repo).

Correr: python -m fabrica optuna_multiclase [--trials N] [--rondas-max N]   (los dos, para pruebas)
"""
import argparse
import io
import json
import tempfile
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import optuna
import pandas as pd

from comun import config
from comun.almacen import almacenes_desde_entorno
from comun.catalogo import cargar_modelo
from comun.ganancia import ganancia_acumulada
from fabrica import comparar_2019 as comparar
from pipeline.estrategias.multiclase_lgbm import a_probabilidad
from pipeline.estrategias.promedio_lgbm import _archivos_por_semilla

N_TRIALS = 60
N_DESEMPATE = 5
LIMITE_TIEMPO = 1.3          # veces el tiempo de puntuar de un modelo de mc_lgbm@v1
RONDAS_MAX = 5000
PARADA = 300                 # rondas sin mejorar la ganancia en 201909 antes de cortar
SEMILLA_BUSQUEDA = config.SEMILLAS_BASE[0]
SEMILLAS_DESEMPATE = config.SEMILLAS_BASE[1:4]  # distintas de la de búsqueda: no premian la suerte
CARPETA = "fabrica/optuna_multiclase/"
RECETA_BASE = "multiclase"
REFERENCIA = "mc_lgbm@v1"  # el modelo contra el que se mide el tiempo de puntuar

# Los rangos del diseño. Los de LightGBM salen del Optuna de Pedro, con dos cambios: el hessiano
# mínimo se abre hacia abajo (en multiclase los hessianos por clase son más chicos) y el bagging no
# baja de 0,3 (el submuestreo ya deja pocas filas). La fracción de CONTINUA llega hasta 0,5: con
# todas las filas un trial puede pasar la hora (3 árboles por ronda).
ESPACIO = {
    "learning_rate": (0.01, 0.05, True),
    "num_leaves": (16, 128, True),
    "feature_fraction": (0.2, 0.5, False),
    "bagging_fraction": (0.3, 1.0, False),
    "min_gain_to_split": (0.01, 0.85, False),
    "min_sum_hessian_in_leaf": (0.1, 150.0, True),
    "peso_baja1": (0.1, 1.0, False),
    "continua_conservada": (0.05, 0.5, True),
}
ENTRENAMIENTO = ("peso_baja1", "continua_conservada")  # van a `entrenamiento`, no a los params


def _receta_base() -> dict:
    return json.loads(comparar.RECETAS.read_text())["recetas"][RECETA_BASE]


def receta_del_trial(trial: optuna.Trial) -> dict:
    """La receta (forma de recetas_2019.json, sin `rondas`) con los valores que propone el trial.
    Lo que no está en ESPACIO queda como en la receta multiclase de hoy."""
    base = _receta_base()
    v = {}
    for nombre, (bajo, alto, log) in ESPACIO.items():
        sugerir = trial.suggest_int if isinstance(bajo, int) else trial.suggest_float
        v[nombre] = sugerir(nombre, bajo, alto, log=log)
        # Optuna solo avisa si un valor fijado a mano (trial encolado o FixedTrial) cae fuera del
        # rango: acá falla, para que ningún trial salga del espacio del diseño.
        if not bajo <= v[nombre] <= alto:
            raise ValueError(f"{nombre}={v[nombre]} fuera del rango [{bajo}, {alto}]")
    params = base["params"] | {k: x for k, x in v.items() if k not in ENTRENAMIENTO} \
        | {"objective": "multiclass", "num_class": 3}
    entrenamiento = base["entrenamiento"] | {k: v[k] for k in ENTRENAMIENTO}
    return {"modelo": base["modelo"], "params": params, "entrenamiento": entrenamiento}


def valores_actuales() -> dict[str, float]:
    """Los valores de la receta multiclase de hoy, con los nombres de ESPACIO (para el trial 0)."""
    base = _receta_base()
    return {k: (base["entrenamiento"][k] if k in ENTRENAMIENTO else base["params"][k]) for k in ESPACIO}


def feval_ganancia(clase: pd.Series, q: float):
    """`feval` de LightGBM: la ganancia máxima de 201909 con el puntaje de producción
    (P(BAJA_1) + P(BAJA_2) corregida por el submuestreo `q`, la misma `a_probabilidad`)."""
    clase = clase.to_numpy()

    def feval(preds, _datos):
        return "ganancia", float(ganancia_acumulada(clase, a_probabilidad(preds, q)).max()), True
    return feval


def entrenar_trial(datos: dict[int, pd.DataFrame], receta: dict, semilla: int,
                   rondas_max: int = RONDAS_MAX) -> tuple[lgb.Booster, int, float]:
    """Entrena con 201903–08 y la receta del trial, mirando 201909 para cortar: cuando la ganancia
    no mejora en PARADA rondas, se queda con la mejor ronda. Devuelve (modelo, mejor ronda,
    ganancia máxima en 201909 en esa ronda).

    El submuestreo y los pesos son los de comparar_2019.multiclase (los mismos que usa
    entrenar_multiclase para producción): cambia la fracción de CONTINUA, no cómo se aplica.
    """
    train = pd.concat([datos[m] for m in comparar.MESES_AJUSTE])
    clase = train.pop(config.CLASE)
    ent = receta["entrenamiento"]
    keep, y, w = comparar.multiclase(clase, ent, semilla)
    train = train[keep]
    valid = datos[comparar.MES_SELECCION]
    clase_valid = valid[config.CLASE]
    X_valid = valid.drop(columns=[config.CLASE])
    # metric None: la única métrica es la ganancia (feval); deterministic y force_row_wise por CLAUDE.md.
    params = receta["params"] | {"seed": semilla, "deterministic": True, "force_row_wise": True, "metric": "None"}
    dtrain = lgb.Dataset(train, label=y, weight=w, params=params)
    dvalid = lgb.Dataset(X_valid, label=clase_valid.map({"CONTINUA": 0, "BAJA_1": 1, "BAJA_2": 2}).to_numpy(),
                         reference=dtrain, params=params)  # mismos bins que el entrenamiento
    del train
    modelo = lgb.train(params, dtrain, num_boost_round=rondas_max, valid_sets=[dvalid], valid_names=["201909"],
                       feval=feval_ganancia(clase_valid, ent["continua_conservada"]),
                       callbacks=[lgb.early_stopping(PARADA, verbose=False)])
    mejor = modelo.best_iteration or rondas_max  # 0 si nunca cortó: entonces usó todas
    ganancia = float(modelo.best_score["201909"]["ganancia"])
    return modelo, mejor, ganancia


def tiempo_puntuar(modelo: lgb.Booster, X: pd.DataFrame) -> float:
    """Segundos que tarda el modelo en puntuar X: el menor de dos intentos, para que no lo mueva
    el ruido de la máquina (es lo que se compara contra la referencia de mc_lgbm@v1)."""
    tiempos = []
    for _ in range(2):
        t0 = time.perf_counter()
        modelo.predict(X, num_iteration=modelo.best_iteration or None)
        tiempos.append(time.perf_counter() - t0)
    return min(tiempos)


ESTUDIO = "optuna_multiclase"


def _restriccion(trial: optuna.trial.FrozenTrial) -> tuple[float]:
    """Para el TPESampler: <= 0 cumple el límite de tiempo, > 0 no."""
    return (trial.user_attrs["restriccion"],)


def buscar(al, datos: dict[int, pd.DataFrame], ref_s: float, tmp: Path, n_trials: int = N_TRIALS,
           rondas_max: int = RONDAS_MAX) -> optuna.Study:
    """Corre la búsqueda hasta tener `n_trials` trials terminados, de a uno, y sube el estudio al
    bucket después de cada uno. Si el bucket ya tiene un estudio, sigue desde ahí.

    Repetible aunque se corte: el sampler se crea de nuevo en cada trial con la semilla
    config.SEMILLA + trials TERMINADOS + 1000 × trials FALLIDOS. TPE solo aprende de los
    terminados. Un corte del spot mata el proceso antes de subir el estudio, así que no deja
    rastro en el bucket: la corrida retomada propone lo mismo que una sin cortes. Un trial que
    falla con un error (unos parámetros que rompen algo) sí queda FAIL en el bucket; ese FAIL
    cambia la semilla, así que al relanzar se propone otra cosa y el mismo error no traba el
    estudio para siempre.
    """
    tmp.mkdir(parents=True, exist_ok=True)
    db, remoto = tmp / "estudio.db", CARPETA + "estudio.db"
    if al.datos.existe(remoto):
        al.datos.bajar(remoto, db)
    storage = optuna.storages.RDBStorage(f"sqlite:///{db}")
    estudio = optuna.create_study(study_name=ESTUDIO, storage=storage, direction="maximize", load_if_exists=True)
    for t in estudio.get_trials(deepcopy=False, states=[optuna.trial.TrialState.RUNNING]):
        storage.set_trial_state_values(t._trial_id, optuna.trial.TrialState.FAIL)  # quedó a medias
    # La receta de hoy va primero (trial 0). Si ese trial falló, se vuelve a encolar: el
    # desempate la necesita terminada como referencia.
    actual = valores_actuales()
    if not any(t.params == actual for t in estudio.get_trials(
            states=[optuna.trial.TrialState.COMPLETE, optuna.trial.TrialState.WAITING])):
        estudio.enqueue_trial(actual)
    X_sel = datos[comparar.MES_SELECCION].drop(columns=[config.CLASE])

    def objetivo(trial: optuna.Trial) -> float:
        receta = receta_del_trial(trial)
        t0 = time.perf_counter()
        modelo, mejor, ganancia = entrenar_trial(datos, receta, SEMILLA_BUSQUEDA, rondas_max)
        segundos = tiempo_puntuar(modelo, X_sel)
        trial.set_user_attr("best_iter", mejor)
        trial.set_user_attr("receta_actual", trial.params == valores_actuales())
        trial.set_user_attr("segundos_entrenar", time.perf_counter() - t0)
        trial.set_user_attr("segundos_puntuar", segundos)
        trial.set_user_attr("razon_tiempo", segundos / ref_s)
        trial.set_user_attr("restriccion", segundos / ref_s - LIMITE_TIEMPO)
        print(f"[optuna] trial {trial.number}: ganancia {ganancia / 1e6:.1f} M, {mejor} rondas, "
              f"puntuar {segundos / ref_s:.2f}× la referencia", flush=True)
        return ganancia

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    while len(terminados := estudio.get_trials(states=[optuna.trial.TrialState.COMPLETE])) < n_trials:
        fallidos = estudio.get_trials(states=[optuna.trial.TrialState.FAIL])
        sampler = optuna.samplers.TPESampler(seed=config.SEMILLA + len(terminados) + 1000 * len(fallidos),
                                             constraints_func=_restriccion)
        estudio = optuna.load_study(study_name=ESTUDIO, storage=storage, sampler=sampler)
        try:
            estudio.optimize(objetivo, n_trials=1)
        finally:
            al.datos.subir(db, remoto)  # también si falló: el trial queda FAIL y no se repite
    return estudio


def candidatos(estudio: optuna.Study, n: int = N_DESEMPATE) -> list[int]:
    """Los trials que van al desempate: los `n` terminados con más ganancia entre los que cumplen el
    límite de tiempo, y el de la receta de hoy siempre, como referencia (normalmente el trial 0).
    Si ninguno cumple, queda solo el de la receta de hoy."""
    terminados = estudio.get_trials(states=[optuna.trial.TrialState.COMPLETE])
    cumplen = [t for t in terminados if t.user_attrs["restriccion"] <= 0]
    elegidos = [t.number for t in sorted(cumplen, key=lambda t: (-t.value, t.number))[:n]]
    actual = [t.number for t in terminados if t.user_attrs.get("receta_actual")][:1]
    return elegidos + [a for a in actual if a not in elegidos]


def desempatar(al, datos: dict[int, pd.DataFrame], estudio: optuna.Study, cand: list[int]) -> pd.DataFrame:
    """Re-entrena cada candidato con SEMILLAS_DESEMPATE (sus rondas fijas, las de la búsqueda) y mide
    la ganancia máxima en 201909 del promedio de sus modelos: el ensamble, como en producción.
    Cada modelo deja sus predicciones de 201909 como checkpoint (un corte del spot no lo repite)."""
    clase = datos[comparar.MES_SELECCION][config.CLASE]
    X_sel = datos[comparar.MES_SELECCION].drop(columns=[config.CLASE])
    filas = []
    for n in cand:
        t = estudio.trials[n]
        receta = receta_del_trial(optuna.trial.FixedTrial(t.params))
        q = receta["entrenamiento"]["continua_conservada"]
        preds = []
        for s in SEMILLAS_DESEMPATE:
            rel = f"{CARPETA}desempate/trial={n}/seed={s}.parquet"
            if not al.datos.existe(rel):
                modelo = comparar.entrenar([datos[m] for m in comparar.MESES_AJUSTE], receta, s, t.user_attrs["best_iter"])
                comparar._escribir(al.datos, rel, pd.DataFrame({"p": a_probabilidad(modelo.predict(X_sel), q)}))
                print(f"[desempate] trial {n}, semilla {s}", flush=True)
            preds.append(comparar._leer(al.datos, rel)["p"].to_numpy())
        filas.append({"trial": n, "ganancia_busqueda": t.value,
                      "ganancia_desempate": float(ganancia_acumulada(clase.to_numpy(), np.mean(preds, axis=0)).max()),
                      "best_iter": t.user_attrs["best_iter"], "razon_tiempo": t.user_attrs["razon_tiempo"]})
    return pd.DataFrame(filas)


def _referencia(al, X_sel: pd.DataFrame, tmp: Path) -> float:
    """Segundos que tarda UN modelo de mc_lgbm@v1 en puntuar 201909 en esta máquina."""
    man, rutas = cargar_modelo(al.modelos, REFERENCIA, tmp / "referencia")
    por_semilla = _archivos_por_semilla(rutas)
    modelo = lgb.Booster(model_file=str(por_semilla[min(por_semilla)]))
    return tiempo_puntuar(modelo, X_sel[man.features])


def optuna_multiclase(al, n_trials: int = N_TRIALS, rondas_max: int = RONDAS_MAX) -> dict:
    """La etapa completa (ver el docstring del módulo). Si ya terminó, devuelve el resumen guardado."""
    if al.datos.existe(CARPETA + "resumen.json"):
        return json.loads(al.datos.leer_bytes(CARPETA + "resumen.json"))
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        receta_base = _receta_base()
        # 201910 se descarta acá mismo: la etapa no lo ve (queda limpio para comparar_2019).
        datos = {m: X for m, X in comparar.matrices(al, receta_base["modelo"], tmp / "historia").items()
                 if m != comparar.MES_TEST}
        if sorted(datos) != [*comparar.MESES_AJUSTE, comparar.MES_SELECCION]:
            raise ValueError(f"meses inesperados: {sorted(datos)}")
        ref_s = _referencia(al, datos[comparar.MES_SELECCION].drop(columns=[config.CLASE]), tmp)
        print(f"[optuna] referencia {REFERENCIA}: {ref_s:.2f} s por modelo en 201909", flush=True)
        estudio = buscar(al, datos, ref_s, tmp / "estudio", n_trials, rondas_max)
        cand = candidatos(estudio)
        tabla = desempatar(al, datos, estudio, cand)
    ganador = int(tabla.sort_values(["ganancia_desempate", "trial"], ascending=[False, True]).iloc[0]["trial"])
    t = estudio.trials[ganador]
    receta = receta_del_trial(optuna.trial.FixedTrial(t.params)) | {"rondas": t.user_attrs["best_iter"]}
    cumplen = sum(x.user_attrs["restriccion"] <= 0 for x in estudio.get_trials(states=[optuna.trial.TrialState.COMPLETE]))
    resumen = {"ganador": ganador, "receta": receta, "ref_s": ref_s, "n_trials": n_trials,
               "trials_que_cumplen_el_limite": cumplen, "semillas_desempate": SEMILLAS_DESEMPATE,
               "desempate": tabla.to_dict("records"),
               "nota": ("ningún trial cumplió el límite de tiempo: el desempate es solo con la receta de hoy"
                        if not any(estudio.trials[c].user_attrs["restriccion"] <= 0 for c in cand) else "")}
    buf = io.BytesIO()
    estudio.trials_dataframe().to_csv(buf, index=False)
    al.datos.escribir_bytes(CARPETA + "trials.csv", buf.getvalue())
    datos_json = json.dumps(resumen, indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x))
    al.datos.escribir_bytes(CARPETA + "resumen.json", datos_json.encode())
    print(f"[optuna] ganador: trial {ganador}\n{tabla.to_string(index=False)}", flush=True)
    return json.loads(datos_json)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--trials", type=int, default=N_TRIALS, help="solo para pruebas")
    p.add_argument("--rondas-max", type=int, default=RONDAS_MAX, help="solo para pruebas")
    args = p.parse_args(argv)
    optuna_multiclase(almacenes_desde_entorno(), args.trials, args.rondas_max)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
