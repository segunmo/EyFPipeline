"""Lee pipeline/produccion.yaml y lo valida antes de procesar nada."""
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from pipeline.estrategias import TIPOS_CORTE

RUTA_DEFAULT = Path(__file__).with_name("produccion.yaml")


@dataclass
class Estrategia:
    id: str
    modulo: str
    modelos: list[str]
    corte: dict
    params: dict = field(default_factory=dict)  # el resto de las claves, p. ej. semillas


@dataclass
class ConfigProduccion:
    campeona: str
    estrategias: dict[str, Estrategia]


def leer_config(ruta: Path = RUTA_DEFAULT) -> ConfigProduccion:
    crudo = yaml.safe_load(Path(ruta).read_text())
    estrategias = {}
    for id_, e in crudo["estrategias"].items():
        e = dict(e)
        estrategias[id_] = Estrategia(id=id_, modulo=e.pop("modulo"), modelos=list(e.pop("modelos")),
                                      corte=dict(e.pop("corte")), params=e)
        if estrategias[id_].corte.get("tipo") not in TIPOS_CORTE:
            raise ValueError(f"{id_}: corte {estrategias[id_].corte!r} desconocido")
    if crudo["campeona"] not in estrategias:
        raise ValueError(f"la campeona {crudo['campeona']!r} no está entre las estrategias")
    return ConfigProduccion(campeona=crudo["campeona"], estrategias=estrategias)
