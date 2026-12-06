"""Publica los 9 LightGBM del baseline del equipo (experimentos/base/) como `base_lgbm@<version>`.

No entrena nada: los modelos se usan tal cual (decisión del alumno, ADR 0019). DESVÍO D13: se
entrenaron sin deterministic/force_row_wise (ver docs/DESVIOS_BASELINE.md); predecir con ellos sí
es determinista. Lo que agrega es
el manifiesto que producción exige (ADR 0010). Antes de publicar verifica:
- cada .txt contra el sha256 de referencia/modelos_base_manifiesto.csv (si cambió, no se publica);
- que las features de cada modelo sean exactamente las columnas de ensamble.json, en orden
  (son las que calcula comun/features.py, FE equipo-v2).

Correr: .venv/bin/python -m fabrica.publicar_base [--origen experimentos/base] [--version v1]
"""
import argparse
import json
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

MODELO_ID = "base_lgbm"
# DESVÍO D11: el ensamble final se entrenó con 201903–201910 (ensamble.json, meses_train_final),
# así que no le queda un mes de 2019 con clase para evaluarlo limpio.
MESES_AJUSTE = list(range(201903, 201911))


def nombre_archivo(semilla: int) -> str:
    return f"trial7_seed{semilla}.txt"


def _commit() -> str:
    """Commit del repo al publicar, para saber con qué código se armó el manifiesto."""
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                              text=True, check=True, cwd=config.RAIZ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "desconocido"  # en la imagen de Docker no hay .git


def publicar_base(modelos: Almacen, origen, version: str) -> Manifiesto:
    """`origen`: carpeta local o gs://... con los .txt y ensamble.json."""
    with tempfile.TemporaryDirectory() as tmp:
        return _publicar(modelos, Almacen(str(origen)), Path(tmp), version)


def _publicar(modelos: Almacen, origen: Almacen, tmp: Path, version: str) -> Manifiesto:
    referencia = pd.read_csv(config.MANIFIESTO_BASE).set_index("archivo")["sha256"]
    ensamble = json.loads(origen.bajar("ensamble.json", tmp / "ensamble.json").read_text())
    if ensamble["meses_train_final"] != MESES_AJUSTE:
        raise ValueError(f"ensamble.json dice meses {ensamble['meses_train_final']}, se esperaba {MESES_AJUSTE}")
    archivos = {}
    for semilla in config.SEMILLAS_BASE:
        ruta = origen.bajar(nombre_archivo(semilla), tmp / nombre_archivo(semilla))
        if huella_archivo(ruta) != referencia[ruta.name]:
            raise ValueError(f"{ruta.name} no coincide con {config.MANIFIESTO_BASE.name}")
        if lgb.Booster(model_file=str(ruta)).feature_name() != ensamble["columnas"]:
            raise ValueError(f"{ruta.name}: sus features no son las columnas de ensamble.json")
        archivos[ruta.name] = ruta
    manifiesto = Manifiesto(
        modelo_id=MODELO_ID, version=version, fe_version=FE_VERSION,
        meses_ajuste=MESES_AJUSTE, semillas=list(config.SEMILLAS_BASE),
        features=ensamble["columnas"],  # DESVÍO D5: incluye numero_de_cliente y foto_mes
        archivos={n: referencia[n] for n in archivos},
        params={"estudio": ensamble["estudio"], "trial": ensamble["modelos"][0]["trial"],
                "arboles": ensamble["modelos"][0]["arboles_entrenados"]},
        commit=_commit(), creado=datetime.now(timezone.utc).isoformat())
    publicar_modelo(modelos, manifiesto, archivos)
    return manifiesto


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--origen", default=str(config.BASE_EQUIPO), help="carpeta o gs://...")
    p.add_argument("--version", default="v1")
    args = p.parse_args(argv)
    al = almacenes_desde_entorno()
    m = publicar_base(al.modelos, args.origen, args.version)
    print(f"publicado {m.modelo_id}@{m.version} en {al.modelos.raiz} ({len(m.archivos)} archivos)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
