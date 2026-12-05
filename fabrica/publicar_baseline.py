"""Publica los 6 LightGBM del baseline del equipo en el catálogo como `baseline_lgbm@<version>`.

No entrena nada: los modelos ya existen (data/modelos_baseline_equipo/). Lo que agrega es el
manifiesto que producción exige (ADR 0010, 0011). Antes de publicar verifica cada archivo
contra el sha256 de referencia/modelos_baseline_equipo_manifiesto.csv: si un modelo cambió,
no se publica.

Correr: .venv/bin/python -m fabrica.publicar_baseline [--origen data/modelos_baseline_equipo] [--version v1]
"""
import argparse
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import lightgbm as lgb
import pandas as pd

from comun import config
from comun.almacen import Almacen, almacenes_desde_entorno
from comun.catalogo import Manifiesto, publicar_modelo
from comun.features import FE_VERSION
from comun.huellas import huella_archivo

MODELO_ID = "baseline_lgbm"
# DESVÍO D4: los modelos finales se entrenaron con 201903–201908 (ver el nombre del archivo).
MESES_AJUSTE = list(range(201903, 201909))


def nombre_archivo(semilla: int) -> str:
    return f"modelo_baseline_201903_201908_seed_{semilla}.txt"


def _commit() -> str:
    """Commit del repo al publicar, para saber con qué código se armó el manifiesto."""
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                              text=True, check=True, cwd=config.RAIZ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "desconocido"  # en la imagen de Docker no hay .git


def publicar_baseline(modelos: Almacen, origen, version: str) -> Manifiesto:
    """`origen`: carpeta local o gs://... (en Cloud Batch los modelos crudos están en un bucket)."""
    with tempfile.TemporaryDirectory() as tmp:
        return _publicar(modelos, Almacen(str(origen)), Path(tmp), version)


def _publicar(modelos: Almacen, origen: Almacen, tmp: Path, version: str) -> Manifiesto:
    referencia = pd.read_csv(config.MANIFIESTO_BASELINE).set_index("archivo")["sha256"]
    archivos = {}
    for semilla in config.SEMILLAS_FINALES:
        ruta = origen.bajar(nombre_archivo(semilla), tmp / nombre_archivo(semilla))
        if huella_archivo(ruta) != referencia[ruta.name]:
            raise ValueError(f"{ruta.name} no coincide con {config.MANIFIESTO_BASELINE.name}")
        archivos[ruta.name] = ruta
    primero = lgb.Booster(model_file=str(archivos[nombre_archivo(config.SEMILLAS_FINALES[0])]))
    manifiesto = Manifiesto(
        modelo_id=MODELO_ID, version=version, fe_version=FE_VERSION,
        meses_ajuste=MESES_AJUSTE, semillas=list(config.SEMILLAS_FINALES),
        features=primero.feature_name(),  # DESVÍO D5: incluye numero_de_cliente y foto_mes
        archivos={n: referencia[n] for n in archivos}, params={"best_iter": primero.num_trees()},
        commit=_commit(), creado=datetime.now(timezone.utc).isoformat())
    publicar_modelo(modelos, manifiesto, archivos)
    return manifiesto


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--origen", default=str(config.MODELOS_BASELINE), help="carpeta o gs://...")
    p.add_argument("--version", default="v1")
    args = p.parse_args(argv)
    al = almacenes_desde_entorno()
    m = publicar_baseline(al.modelos, args.origen, args.version)
    print(f"publicado {m.modelo_id}@{m.version} en {al.modelos.raiz} ({len(m.archivos)} archivos)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
