"""Paridad de punta a punta: la tubería nueva reproduce el baseline del equipo en 201910.

Arma las features de 201910 desde la historia SEMBRADA (siembra + FE portado), toma la clase
reconstruida por la siembra y puntúa con baseline_lgbm@v1 del catálogo. La ganancia media de
las 6 semillas tiene que dar exactamente la de referencia/modelos_baseline_equipo_manifiesto.csv
(288.567M a 4.000 y 288.750M a 4.500). Si da, la siembra, la clase, el FE y la carga de
modelos son los del equipo. Es una comprobación de reproducibilidad, no una decisión: 201910
es el mes de test y se declara así ante la guarda.

Correr (después de make sembrar y make publicar-baseline): .venv/bin/python -m pipeline.verificar_paridad
"""
import io
import tempfile
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from comun import config, ganancia
from comun.almacen import almacenes_desde_entorno
from comun.catalogo import cargar_modelo
from comun.features import calcular_features
from comun.meses import verificar_meses
from pipeline.estrategias import cargar_estrategia

MES = 201910
CORTES = (4000, 4500)


def main() -> int:
    verificar_meses([MES], "test")
    al = almacenes_desde_entorno()
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        rutas = [al.datos.bajar(f"historia/reparado/foto_mes={m}/data.parquet", t / f"{m}.parquet")
                 for m in (201908, 201909, MES)]
        con = duckdb.connect()
        lista = ", ".join(f"'{r.as_posix()}'" for r in rutas)
        con.execute(f"CREATE VIEW historia AS SELECT * FROM read_parquet([{lista}], union_by_name=true)")
        X = calcular_features(con, "historia", [MES])
        con.close()
        clase = pd.read_parquet(io.BytesIO(al.datos.leer_bytes(f"historia/clase/foto_mes={MES}/data.parquet")))
        X = X.merge(clase, on=[config.ID, config.MES], how="left", validate="one_to_one")
        artefactos = {"baseline_lgbm@v1": cargar_modelo(al.modelos, "baseline_lgbm@v1", t / "modelos")}
        estrategia = cargar_estrategia("promedio_lgbm")
        por_semilla = {s: ganancia.ganancia_acumulada(X[config.CLASE], estrategia.puntuar(X, artefactos, {"semillas": [s]}))
                       for s in config.SEMILLAS_FINALES}
    referencia = pd.read_csv(config.MANIFIESTO_BASELINE)
    ok = True
    for k in CORTES:
        obtenida = np.mean([g[k] for g in por_semilla.values()])
        esperada = referencia[f"ganancia_201910_k{k}"].mean()
        ok &= obtenida == esperada
        print(f"{k} envíos: {obtenida / 1e6:.3f}M (referencia {esperada / 1e6:.3f}M) "
              f"{'OK' if obtenida == esperada else 'DISTINTA'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
