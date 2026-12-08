"""Etapa `comparar_2019`: modelos candidatos contra el base, en igualdad de condiciones (T6, T7).

Modelos (referencia/recetas_2019.json):
- `base`: el baseline de Pedro (FE equipo-v2).
- `br`: Bayesian Ridge de Pedro (FE bayesian-ridge-v4, ADR 0023). Comparado en T6.
- `drift`: experimento A de T7. El MISMO modelo que `base` (params, rondas, semillas, meses) con
  el FE equipo-v2-drift (comun/features_drift.py): un solo eje cambia, el tratamiento del drift.
  No se adoptó (gana 201910, pierde 201909).
- `multiclase`: pieza B de T7. El MISMO modelo que `base` (FE, params, rondas, semillas, meses)
  entrenado de otra forma (`entrenamiento` en la receta, ver `multiclase()`): tres clases, las
  BAJA_1 a medio peso y el 20 % de los CONTINUA.

Pregunta: ¿cuál de los dos modelos de Pedro va de campeona, y con qué corte de envíos (Q3)?
Pedro los comparó con UNA semilla. Acá cada uno se entrena con su receta (params y rondas de su
ensamble final, referencia/recetas_2019.json) y las 9 semillas de producción, con 201903–201908,
y se evalúa el ENSAMBLE (promedio de las 9) en 201909 y 201910. Solo 2019 (Q5).

- 201910 es el mes limpio: ninguno de los dos lo vio al elegir hiperparámetros.
- 201909 es el mes con el que Optuna eligió hiperparámetros y rondas de cada modelo: va como
  referencia y favorece a los dos por igual.

Cada modelo usa SU FE, el mismo código que producción (comun/features.py,
comun/features_br.py con el imputador del catálogo verificado por sha256, y
comun/features_drift.py), sobre la historia sembrada de 2019 (historia/reparado y historia/clase
del almacén de datos). La receta dice el FE en `fe`; si no lo dice, es el del manifiesto de
`modelo`. `modelo` da además la lista de columnas esperada.

Receta de entrenamiento, la de las notebooks de Pedro (salvo `multiclase`, que la cambia):
- etiqueta 1 = BAJA_1 o BAJA_2 (clase_binaria2), 0 = CONTINUA;
- pesos 1 / 1,00001 (BAJA_1) / 1,00002 (BAJA_2), como en sus notebooks (no cambian nada a efectos
  prácticos, pero así la receta es la suya);
- además, deterministic=True y force_row_wise=True (CLAUDE.md). Pedro no los usó (DESVÍO D13);
  acá se aplican a los dos modelos por igual, así que la comparación sigue siendo pareja.

Salidas en el almacén de datos, en fabrica/comparar_2019/:
- predicciones/<modelo>/seed=<s>.parquet: el checkpoint de cada modelo entrenado. La etapa es
  idempotente: si Cloud Batch la corta (spot), al reintentar sigue desde el último.
- resumen.json y curvas.csv: AUC, ganancia máxima y envíos óptimos del ensamble y de cada semilla,
  y la curva de ganancia del ensamble de 1.000 a 10.000 envíos, cada 250.
- En resumen.json, `contra_base`: bootstrap pareado por clientes de la diferencia de ganancia
  máxima de cada modelo contra el base (mismos clientes remuestreados para los dos), con su
  intervalo del 90 % y la proporción de remuestreos en que gana el modelo.

Correr: python -m fabrica comparar_2019 [--modelos base br drift multiclase] [--semillas 1977 ...] [--rondas N]
Por defecto corre todas las recetas; las que ya tienen sus checkpoints no se reentrenan.
(--rondas y --semillas son para pruebas: la comparación de verdad usa las de la receta y config).
"""
import argparse
import io
import json
import tempfile
import time
from pathlib import Path

import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd

from comun import config, features, features_br, features_drift
from comun.almacen import Almacen, almacenes_desde_entorno
from comun.catalogo import FES, bajar_archivo, leer_manifiesto
from comun.ganancia import ganancia_acumulada
from comun.meses import verificar_meses
from comun.metricas import auc
from pipeline.estrategias.multiclase_lgbm import a_probabilidad

RECETAS = config.RAIZ / "referencia" / "recetas_2019.json"
MESES_AJUSTE = verificar_meses(range(201903, 201909), "ajuste")
MES_SELECCION = verificar_meses([201909], "seleccion")[0]
MES_TEST = verificar_meses([201910], "test")[0]
CARPETA = "fabrica/comparar_2019/"
GRILLA = np.arange(1000, 10_001, 250)  # envíos en los que se informa la curva
PESOS = {"BAJA_1": 1.00001, "BAJA_2": 1.00002}  # el truco de Pedro para distinguir las clases
REMUESTREOS = 1000     # bootstrap pareado contra el base
CORTE_PRODUCCION = 4500  # top_n de base_9s y br_9s (ADR 0025): la ganancia que importa en producción


def _leer(almacen: Almacen, rel: str) -> pd.DataFrame:
    return pd.read_parquet(io.BytesIO(almacen.leer_bytes(rel)))


def _escribir(almacen: Almacen, rel: str, df: pd.DataFrame) -> None:
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    almacen.escribir_bytes(rel, buf.getvalue())


def _historia(datos: Almacen, tmp: Path, ultimo: int, tipo: str = "reparado") -> list[Path]:
    """Baja historia/<tipo> de 201901 a `ultimo` (los hist_* necesitan toda la historia)."""
    meses = [m for m in range(201901, ultimo + 1) if 1 <= m % 100 <= 12]
    return [datos.bajar(f"historia/{tipo}/foto_mes={m}/data.parquet", tmp / tipo / f"{m}.parquet") for m in meses]


def _vista(con, rutas: list[Path]) -> None:
    lista = ", ".join(f"'{r.as_posix()}'" for r in rutas)
    con.execute(f"CREATE OR REPLACE VIEW historia AS SELECT * FROM read_parquet([{lista}], union_by_name=true)")


def matrices(al, modelo_ref: str, tmp: Path, fe_version: str | None = None,
             tipo=np.float32) -> dict[int, pd.DataFrame]:
    """Features de `fe_version` (por defecto, el FE del modelo) para 201903–201910, mes por mes, en
    `tipo`, con la clase pegada. float32 por defecto (memoria: el FE de Bayesian Ridge tiene 3.026
    columnas); entrenar_multiclase pide float64, el tipo con el que producción puntúa."""
    man = leer_manifiesto(al.modelos, modelo_ref)
    fe_version = fe_version or man.fe_version
    meses = [*MESES_AJUSTE, MES_SELECCION, MES_TEST]
    rutas = _historia(al.datos, tmp, max(meses))
    con = duckdb.connect()
    con.execute("SET enable_progress_bar = false")
    try:
        if fe_version == features_drift.FE_VERSION:
            # Experimento A (T7): la historia con el tratamiento de drift; percentil y moda se
            # calculan dentro de cada mes, así que tratar toda la historia junta no mira adelante.
            _vista(con, rutas)
            features_drift.historia_drift(con, "historia", "historia_tratada")
            con.execute("CREATE OR REPLACE VIEW historia AS SELECT * FROM historia_tratada")
            calcular = features_drift.calcular_features_drift
        elif FES[fe_version] is None:
            _vista(con, rutas)
            calcular = features.calcular_features
        else:
            # Bayesian Ridge: imputar la historia con el imputador PUBLICADO (sha256 verificado),
            # el mismo que usa producción; se ajustó con 201903–201908, así que no vio 09 ni 10.
            art = features_br.cargar_imputador(
                bajar_archivo(al.modelos, modelo_ref, man, FES[fe_version], tmp / "modelos"))
            _vista(con, rutas)
            imputado = pd.concat([features_br.imputar_mes(con, "historia", m, art)
                                  for m in range(201901, max(meses) + 1) if 1 <= m % 100 <= 12])
            con.register("imputado_df", imputado)
            con.execute("CREATE TABLE imputado AS SELECT * FROM imputado_df")
            con.unregister("imputado_df")
            del imputado
            con.execute("CREATE OR REPLACE VIEW historia AS SELECT * FROM imputado")
            calcular = features_br.calcular_features_br
        clase = pd.concat([_leer(al.datos, f"historia/clase/foto_mes={m}/data.parquet") for m in meses])
        salida = {}
        for m in meses:
            X = calcular(con, "historia", [m])
            if list(X.columns) != man.features:
                raise ValueError(f"{modelo_ref}: las features de {m} no son las del manifiesto")
            # Las claves se toman ANTES de pasar a float32: en float32 un numero_de_cliente pierde
            # precisión y el cruce con la clase falla. Como feature (DESVÍO D5) sí va en float32,
            # igual en los dos modelos: con max_bin 31 el redondeo no cambia los cortes.
            claves = X[[config.ID]].astype("int64").assign(**{config.MES: m})
            X = X.astype(tipo)
            X = X.join(claves.merge(clase, on=[config.ID, config.MES], how="left")[[config.CLASE]])
            if X[config.CLASE].isna().any():
                raise ValueError(f"{m}: hay clientes sin clase (la siembra la tiene completa hasta 201910)")
            salida[m] = X
            print(f"[{modelo_ref}] features {m}: {X.shape}", flush=True)
        return salida
    finally:
        con.close()


def multiclase(clase: pd.Series, entrenamiento: dict, semilla: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Pieza B de T7 (la forma de entrenar de Emmanuel Valdez): (filas que quedan, etiqueta, peso).

    - Multiclase: CONTINUA = 0, BAJA_1 = 1, BAJA_2 = 2. El modelo distingue a la BAJA_2 (la que
      paga) de la BAJA_1 (se va el mes que viene: estimularla cuesta y no paga), en vez de
      mezclarlas en una sola clase positiva.
    - Las BAJA_1 pesan `peso_baja1` (0,5): cuentan, pero menos que la clase que paga.
    - De los CONTINUA queda una fracción al azar (`continua_conservada`, 0,2); las bajas quedan
      todas. Con la semilla del modelo: cada semilla del ensamble ve otros CONTINUA.
    """
    keep = (np.random.default_rng(semilla).random(len(clase)) < entrenamiento["continua_conservada"]) \
        | (clase != "CONTINUA").to_numpy()
    c = clase[keep]
    y = c.map({"CONTINUA": 0, "BAJA_1": 1, "BAJA_2": 2}).to_numpy()
    if np.isnan(y.astype(float)).any():
        raise ValueError(f"clases inesperadas: {sorted(set(c) - {'CONTINUA', 'BAJA_1', 'BAJA_2'})}")
    w = np.where(c == "BAJA_1", entrenamiento["peso_baja1"], 1.0)
    return keep, y, w


def entrenar_y_predecir(datos_mes: dict[int, pd.DataFrame], receta: dict, semilla: int,
                        rondas: int) -> dict[int, np.ndarray]:
    """Un LightGBM con la receta y 201903–201908; devuelve las probabilidades de 09 y 10.

    Sin `entrenamiento` en la receta, es la de Pedro: binario BAJA_1 ∪ BAJA_2 contra CONTINUA, con
    todas las filas. Con `entrenamiento.objetivo = multiclase` (pieza B de T7), ver `multiclase`;
    el puntaje es P(BAJA_1) + P(BAJA_2), corregido por el submuestreo para que quede en la escala
    de las probabilidades del base (es monótona: no cambia el orden de un modelo, sí el promedio
    del ensamble, que así promedia probabilidades comparables).
    """
    modelo = entrenar([datos_mes[m] for m in MESES_AJUSTE], receta, semilla, rondas)
    ent = receta.get("entrenamiento")
    salida = {}
    for m in (MES_SELECCION, MES_TEST):
        p = modelo.predict(datos_mes[m].drop(columns=[config.CLASE]))
        if ent is not None:
            p = a_probabilidad(p, ent["continua_conservada"])  # la misma que usa producción
        salida[m] = p
    return salida


def entrenar(meses: list[pd.DataFrame], receta: dict, semilla: int, rondas: int) -> lgb.Booster:
    """Un LightGBM con la receta sobre los meses dados (cada uno con la clase pegada). Lo usan esta
    etapa (201903–08) y fabrica/entrenar_multiclase.py (201903–10, para producción)."""
    train = pd.concat(meses)
    clase = train.pop(config.CLASE)
    params = receta["params"] | {"seed": semilla, "deterministic": True, "force_row_wise": True}
    ent = receta.get("entrenamiento")
    if ent is None:
        y = clase.isin(config.POSITIVOS_MODELO).astype(int).to_numpy()
        w = clase.map(PESOS).fillna(1.0).to_numpy()
    elif ent["objetivo"] == "multiclase":
        keep, y, w = multiclase(clase, ent, semilla)
        train = train[keep]
        params |= {"objective": "multiclass", "num_class": 3}
    else:
        raise ValueError(f"entrenamiento desconocido: {ent['objetivo']}")
    return lgb.train(params, lgb.Dataset(train, label=y, weight=w, params=params), num_boost_round=rondas)


def _metricas(clase: pd.Series, p: np.ndarray) -> dict:
    g = ganancia_acumulada(clase.to_numpy(), p)
    k = int(np.argmax(g))
    return {"auc": auc((clase == config.POSITIVO_GANANCIA).astype(int).to_numpy(), p),
            "ganancia_max": float(g[k]), "envios_optimos": k,
            # más envíos que clientes (solo en los tests chicos): se estimula a todos
            "curva": g[np.minimum(GRILLA, len(g) - 1)].tolist()}


def resumir(al, modelos: list[str], semillas: list[int], datos_clase: dict[int, pd.Series]) -> dict:
    """Ensamble (promedio de las semillas) y cada semilla, en 201909 y 201910."""
    resumen = {"meses_ajuste": MESES_AJUSTE, "semillas": semillas, "grilla_envios": GRILLA.tolist(),
               "modelos": {}}
    filas, ensambles = [], {}
    for nombre in modelos:
        preds = {s: _leer(al.datos, f"{CARPETA}predicciones/{nombre}/seed={s}.parquet") for s in semillas}
        por_mes = {}
        for m in (MES_SELECCION, MES_TEST):
            clase = datos_clase[m]
            ps = {s: preds[s][str(m)].to_numpy()[:len(clase)] for s in semillas}  # sin el relleno
            ensambles[nombre, m] = np.mean(list(ps.values()), axis=0)
            ens = _metricas(clase, ensambles[nombre, m])
            por_semilla = {s: _metricas(clase, p) for s, p in ps.items()}
            gan = np.array([v["ganancia_max"] for v in por_semilla.values()])
            por_mes[str(m)] = {"ensamble": ens, "semillas_ganancia_max_media": float(gan.mean()),
                               "semillas_ganancia_max_desvio": float(gan.std(ddof=1)) if len(gan) > 1 else 0.0,
                               "por_semilla": {str(s): {k: v for k, v in r.items() if k != "curva"}
                                               for s, r in por_semilla.items()}}
            filas += [{"modelo": nombre, "foto_mes": m, "envios": int(e), "ganancia": g}
                      for e, g in zip(GRILLA, ens["curva"])]
        resumen["modelos"][nombre] = por_mes
    if "base" in modelos:
        resumen["contra_base"] = {
            nombre: {str(m): contra_base(datos_clase[m], ensambles["base", m], ensambles[nombre, m])
                     for m in (MES_SELECCION, MES_TEST)}
            for nombre in modelos if nombre != "base"}
    al.datos.escribir_bytes(CARPETA + "resumen.json", json.dumps(resumen, indent=1).encode())
    buf = io.BytesIO()
    pd.DataFrame(filas).to_csv(buf, index=False)
    al.datos.escribir_bytes(CARPETA + "curvas.csv", buf.getvalue())
    return resumen


def contra_base(clase: pd.Series, p_base: np.ndarray, p_otro: np.ndarray) -> dict:
    """Bootstrap pareado por clientes: diferencia (otro − base) de la ganancia máxima y de la
    ganancia en el corte de producción. Los dos modelos se miden sobre la MISMA muestra de
    clientes en cada remuestreo, así la diferencia no carga el ruido de qué clientes tocaron."""
    pago = np.where(clase.to_numpy() == config.POSITIVO_GANANCIA, config.GANANCIA_ACIERTO,
                    -config.COSTO_ESTIMULO).astype(np.float64)
    rng = np.random.default_rng(config.SEMILLA)
    dif_max, dif_corte = [], []
    for _ in range(REMUESTREOS):
        i = rng.integers(0, len(pago), len(pago))
        g_b = np.cumsum(pago[i][np.argsort(-p_base[i], kind="stable")])
        g_o = np.cumsum(pago[i][np.argsort(-p_otro[i], kind="stable")])
        k = min(CORTE_PRODUCCION, len(pago)) - 1
        dif_max.append(g_o.max() - g_b.max())
        dif_corte.append(g_o[k] - g_b[k])

    def resumen(d):
        d = np.asarray(d)
        return {"media": float(d.mean()), "ic90": [float(np.quantile(d, 0.05)), float(np.quantile(d, 0.95))],
                "prob_gana": float((d > 0).mean())}
    return {"ganancia_max": resumen(dif_max), f"ganancia_top{CORTE_PRODUCCION}": resumen(dif_corte)}


def _clase_eval(datos: Almacen) -> dict[int, pd.Series]:
    """La clase de 09 y 10 en el orden de las features (numero_de_cliente creciente)."""
    return {m: _leer(datos, f"historia/clase/foto_mes={m}/data.parquet").sort_values(config.ID)[config.CLASE]
            .reset_index(drop=True) for m in (MES_SELECCION, MES_TEST)}


def comparar(al, modelos: list[str], semillas: list[int], rondas: int | None = None) -> dict:
    recetas = json.loads(RECETAS.read_text())["recetas"]
    clase_eval = _clase_eval(al.datos)
    with tempfile.TemporaryDirectory() as tmp:
        for nombre in modelos:
            receta = recetas[nombre]
            faltan = [s for s in semillas
                      if not al.datos.existe(f"{CARPETA}predicciones/{nombre}/seed={s}.parquet")]
            if not faltan:
                print(f"[{nombre}] las {len(semillas)} semillas ya estaban (checkpoint)", flush=True)
                continue
            datos_mes = matrices(al, receta["modelo"], Path(tmp) / nombre, receta.get("fe"))
            for m, clase in clase_eval.items():  # el orden de las filas tiene que ser el de la clase
                if not datos_mes[m][config.CLASE].reset_index(drop=True).equals(clase):
                    raise ValueError(f"{nombre} {m}: las filas no están en el orden de la clase")
            for s in faltan:
                t0 = time.perf_counter()
                p = entrenar_y_predecir(datos_mes, receta, s, rondas or receta["rondas"])
                _escribir(al.datos, f"{CARPETA}predicciones/{nombre}/seed={s}.parquet", _por_mes_desigual(p))
                print(f"[{nombre}] semilla {s}: {time.perf_counter() - t0:.0f} s", flush=True)
            del datos_mes
    resumen = resumir(al, modelos, semillas, clase_eval)
    imprimir(resumen)
    return resumen


def imprimir(resumen: dict) -> None:
    for nombre, r in resumen["modelos"].items():
        for m, x in r.items():
            e = x["ensamble"]
            print(f"{nombre} {m}: ganancia ensamble {e['ganancia_max'] / 1e6:.1f} M en {e['envios_optimos']} envíos, "
                  f"AUC {e['auc']:.4f}; semillas {x['semillas_ganancia_max_media'] / 1e6:.1f} ± "
                  f"{x['semillas_ganancia_max_desvio'] / 1e6:.1f} M", flush=True)
    for nombre, por_mes in resumen.get("contra_base", {}).items():
        for m, r in por_mes.items():
            for metrica, d in r.items():
                print(f"{nombre} − base {m} {metrica}: {d['media'] / 1e6:+.1f} M, IC 90 % "
                      f"[{d['ic90'][0] / 1e6:+.1f}; {d['ic90'][1] / 1e6:+.1f}], gana en {d['prob_gana']:.0%}", flush=True)


def _por_mes_desigual(p: dict[int, np.ndarray]) -> pd.DataFrame:
    """09 y 10 tienen distinta cantidad de clientes: una columna por mes, con NaN de relleno al final."""
    n = max(len(v) for v in p.values())
    return pd.DataFrame({str(m): np.pad(v, (0, n - len(v)), constant_values=np.nan) for m, v in p.items()})


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    recetas = sorted(json.loads(RECETAS.read_text())["recetas"])
    p.add_argument("--modelos", nargs="+", default=recetas, choices=recetas)
    p.add_argument("--semillas", nargs="+", type=int, default=config.SEMILLAS_BASE)
    p.add_argument("--rondas", type=int, help="solo para pruebas: pisa las rondas de la receta")
    p.add_argument("--ver", action="store_true", help="solo imprime el resumen ya guardado (no entrena)")
    args = p.parse_args(argv)
    al = almacenes_desde_entorno()
    if args.ver:
        imprimir(json.loads(al.datos.leer_bytes(CARPETA + "resumen.json")))
        return 0
    comparar(al, args.modelos, args.semillas, args.rondas)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
