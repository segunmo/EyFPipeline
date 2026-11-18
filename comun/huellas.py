"""Huellas SHA-256 de archivos y de arreglos de predicciones.

Sirven para comprobar el determinismo sin versionar datos: si dos corridas dan la misma
huella, dieron exactamente los mismos bytes. La huella sí se puede commitear (no revela nada
de los clientes); el modelo o la predicción, no.
"""
import hashlib
from pathlib import Path

import numpy as np


def huella_archivo(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        # Por bloques de 1 MB: los modelos pesan 55 MB y no hace falta tenerlos enteros en memoria.
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def huella_arreglo(a) -> str:
    """Huella de los bytes de `a` en float64 contiguo: misma predicción ⇔ misma huella."""
    return hashlib.sha256(np.ascontiguousarray(a, dtype=np.float64).tobytes()).hexdigest()
