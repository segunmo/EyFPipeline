"""Etapa `entrenar_multiclase`: los 9 LightGBM multiclase de producción, publicados como `mc_lgbm@<v>`
(ADR 0026, la pieza B de T7).

Es la receta `multiclase` de referencia/recetas_2019.json, la que se comparó con el base en
`comparar_2019`: FE del base (equipo-v2), sus params y rondas, tres clases, las BAJA_1 a peso 0,5 y
el 20 % de los CONTINUA. Cambia solo lo que cambia entre la comparación y producción, igual que con
los modelos de Pedro:
- se entrena con 201903–201910 (los mismos meses que los modelos base_lgbm@v1, DESVÍO D11), no
  con 201903–08;
- las features van en float64, el tipo con el que producción puntúa (la comparación usaba float32
  por memoria; la diferencia es de redondeo y no cambia el resultado de la comparación).

Checkpoints en <datos>/fabrica/entrenar_multiclase/: un .txt por semilla. Si Cloud Batch corta la
VM (spot), al reintentar sigue desde el último. Al final publica en el catálogo con el manifiesto
(sha256 de cada archivo; `params.continua_conservada` es lo que la estrategia multiclase_lgbm
necesita para corregir el submuestreo). Si la versión ya está publicada, no hace nada.

Correr: python -m fabrica entrenar_multiclase [--version v1] [--rondas N] [--semillas ...]
(--rondas y --semillas son para pruebas.)
"""
import argparse
import json
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import lightgbm as lgb
import numpy as np

from comun import config, features
from comun.almacen import almacenes_desde_entorno
from comun.catalogo import Manifiesto, leer_manifiesto, publicar_modelo
from comun.huellas import huella_archivo
from comun.meses import verificar_mes_historia
from fabrica import comparar_2019 as comparar
from fabrica.publicar_base import MESES_AJUSTE, _commit

MODELO_ID = "mc_lgbm"
RECETA = "multiclase"
CARPETA = "fabrica/entrenar_multiclase/"


def nombre_archivo(semilla: int) -> str:
    return f"multiclase_seed{semilla}.txt"


def entrenar_multiclase(al, version: str, semillas: list[int], rondas: int | None = None) -> Manifiesto:
    for m in MESES_AJUSTE:
        verificar_mes_historia(m)
    ref = f"{MODELO_ID}@{version}"
    if al.modelos.existe(f"catalogo/{MODELO_ID}/{version}/manifest.json"):
        print(f"{ref} ya está publicado: no se entrena", flush=True)
        return leer_manifiesto(al.modelos, ref)
    receta = json.loads(comparar.RECETAS.read_text())["recetas"][RECETA]
    rondas = rondas or receta["rondas"]
    base = leer_manifiesto(al.modelos, receta["modelo"])  # da las columnas (las del base)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        faltan = [s for s in semillas if not al.datos.existe(CARPETA + nombre_archivo(s))]
        if faltan:
            datos_mes = comparar.matrices(al, receta["modelo"], tmp / "historia", tipo=np.float64)
            if sorted(datos_mes) != MESES_AJUSTE:
                raise ValueError(f"se esperaban los meses {MESES_AJUSTE} y hay {sorted(datos_mes)}")
            for s in faltan:
                t0 = time.perf_counter()
                modelo = comparar.entrenar([datos_mes[m] for m in MESES_AJUSTE], receta, s, rondas)
                ruta = tmp / nombre_archivo(s)
                modelo.save_model(str(ruta))
                al.datos.subir(ruta, CARPETA + nombre_archivo(s))
                print(f"[{RECETA}] semilla {s}: {time.perf_counter() - t0:.0f} s", flush=True)
            del datos_mes
        archivos = {}
        for s in semillas:
            ruta = al.datos.bajar(CARPETA + nombre_archivo(s), tmp / "modelos" / nombre_archivo(s))
            if lgb.Booster(model_file=str(ruta)).feature_name() != base.features:
                raise ValueError(f"{ruta.name}: sus features no son las de {receta['modelo']}")
            archivos[ruta.name] = ruta
        manifiesto = Manifiesto(
            modelo_id=MODELO_ID, version=version, fe_version=features.FE_VERSION,
            meses_ajuste=list(MESES_AJUSTE), semillas=list(semillas), features=base.features,
            archivos={n: huella_archivo(r) for n, r in archivos.items()},
            params={"receta": RECETA, "rondas": rondas, **receta["entrenamiento"]},
            commit=_commit(), creado=datetime.now(timezone.utc).isoformat())
        publicar_modelo(al.modelos, manifiesto, archivos)
    print(f"publicado {ref} en {al.modelos.raiz} ({len(archivos)} modelos)", flush=True)
    return manifiesto


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", default="v1")
    p.add_argument("--semillas", nargs="+", type=int, default=config.SEMILLAS_BASE)
    p.add_argument("--rondas", type=int, help="solo para pruebas: pisa las rondas de la receta")
    args = p.parse_args(argv)
    entrenar_multiclase(almacenes_desde_entorno(), args.version, args.semillas, args.rondas)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
