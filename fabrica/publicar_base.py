"""Publica en el catálogo los modelos que Pedro dejó en experimentos/ (no entrena nada).

Dos modelos (ADR 0019 y 0023), cada uno con su FE:
- `base` → `base_lgbm@<version>`: los 9 LightGBM de experimentos/base/ (trial 7, FE equipo-v2).
- `br`   → `br_lgbm@<version>`: los 9 LightGBM de experimentos/bayesian_ridge/ (trial 27, FE
  bayesian-ridge-v4) y su imputador.joblib, que el FE necesita en producción.

Los modelos se usan tal cual (decisión del alumno, ADR 0019). DESVÍO D13: se entrenaron sin
deterministic/force_row_wise (ver docs/DESVIOS_BASELINE.md); predecir con ellos sí es determinista.
Lo que agrega es el manifiesto que producción exige (ADR 0010). Antes de publicar verifica:
- cada archivo contra el sha256 de referencia/modelos_<modelo>_manifiesto.csv (si cambió, no se
  publica: el imputador es un pickle, y solo se acepta el que se revisó);
- que las features de cada modelo sean exactamente las columnas de su ensamble.json, en orden
  (son las que calcula su FE).

Correr: .venv/bin/python -m fabrica.publicar_base [--modelo base|br] [--origen <carpeta>] [--version v1]
"""
import argparse
import json
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import lightgbm as lgb
import pandas as pd

from comun import config, features, features_br
from comun.almacen import Almacen, almacenes_desde_entorno
from comun.catalogo import FES, Manifiesto, publicar_modelo
from comun.huellas import huella_archivo

# DESVÍO D11: los ensambles finales se entrenaron con 201903–201910 (ensamble.json,
# meses_train_final), así que no les queda un mes de 2019 con clase para evaluarlos limpio.
MESES_AJUSTE = list(range(201903, 201911))


@dataclass(frozen=True)
class Origen:
    modelo_id: str
    trial: int           # los .txt se llaman trial<trial>_seed<semilla>.txt
    fe_version: str
    carpeta: Path        # dónde están en el repo
    manifiesto: Path     # sha256 de referencia de cada archivo


ORIGENES = {
    "base": Origen("base_lgbm", 7, features.FE_VERSION, config.BASE_EQUIPO, config.MANIFIESTO_BASE),
    "br": Origen("br_lgbm", 27, features_br.FE_VERSION, config.BR_EQUIPO, config.MANIFIESTO_BR),
}
MODELO_ID = ORIGENES["base"].modelo_id


def nombre_archivo(semilla: int, trial: int = 7) -> str:
    return f"trial{trial}_seed{semilla}.txt"


def _commit() -> str:
    """Commit del repo al publicar, para saber con qué código se armó el manifiesto."""
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                              text=True, check=True, cwd=config.RAIZ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "desconocido"  # en la imagen de Docker no hay .git


def publicar_base(modelos: Almacen, origen, version: str, modelo: str = "base") -> Manifiesto:
    """`origen`: carpeta local o gs://... con los .txt, ensamble.json y lo que pida el FE."""
    with tempfile.TemporaryDirectory() as tmp:
        return _publicar(modelos, Almacen(str(origen)), Path(tmp), version, ORIGENES[modelo])


def _publicar(modelos: Almacen, origen: Almacen, tmp: Path, version: str, o: Origen) -> Manifiesto:
    referencia = pd.read_csv(o.manifiesto).set_index("archivo")["sha256"]
    ensamble = json.loads(origen.bajar("ensamble.json", tmp / "ensamble.json").read_text())
    if ensamble["meses_train_final"] != MESES_AJUSTE:
        raise ValueError(f"ensamble.json dice meses {ensamble['meses_train_final']}, se esperaba {MESES_AJUSTE}")

    def bajar_verificado(nombre: str) -> Path:
        ruta = origen.bajar(nombre, tmp / nombre)
        if huella_archivo(ruta) != referencia[nombre]:
            raise ValueError(f"{nombre} no coincide con {o.manifiesto.name}")
        return ruta

    archivos = {}
    for semilla in config.SEMILLAS_BASE:
        ruta = bajar_verificado(nombre_archivo(semilla, o.trial))
        if lgb.Booster(model_file=str(ruta)).feature_name() != ensamble["columnas"]:
            raise ValueError(f"{ruta.name}: sus features no son las columnas de ensamble.json")
        archivos[ruta.name] = ruta
    extra = FES[o.fe_version]  # el imputador, si el FE lo necesita
    if extra is not None:
        archivos[extra] = bajar_verificado(extra)
    manifiesto = Manifiesto(
        modelo_id=o.modelo_id, version=version, fe_version=o.fe_version,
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
    p.add_argument("--modelo", choices=sorted(ORIGENES), default="base")
    p.add_argument("--origen", help="carpeta o gs://... (por defecto, la del repo)")
    p.add_argument("--version", default="v1")
    args = p.parse_args(argv)
    al = almacenes_desde_entorno()
    origen = args.origen or str(ORIGENES[args.modelo].carpeta)
    m = publicar_base(al.modelos, origen, args.version, args.modelo)
    print(f"publicado {m.modelo_id}@{m.version} en {al.modelos.raiz} ({len(m.archivos)} archivos)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
