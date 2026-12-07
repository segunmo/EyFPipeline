"""Lee pipeline/produccion.yaml y lo valida antes de procesar nada."""
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from pipeline.estrategias import TIPOS_CORTE, envios

RUTA_DEFAULT = Path(__file__).with_name("produccion.yaml")


@dataclass
class Estrategia:
    id: str
    modulo: str
    modelos: list[str]
    corte: dict
    params: dict = field(default_factory=dict)  # el resto de las claves, p. ej. semillas


@dataclass
class Tiempo:
    """Presupuesto de un mes en segundos, contado desde la subida del archivo (ADR 0018)."""
    limite_s: int        # límite duro de la consigna: 15 min
    margen_s: int        # hasta acá llega el trabajo planificado; el resto es latencia y variabilidad
    objetivo_uso_s: int  # piso de trabajo útil que se busca usar (inferencia + reentreno, T5)


@dataclass
class ConfigProduccion:
    campeona: str
    estrategias: dict[str, Estrategia]
    tiempo: Tiempo


def leer_config(ruta: Path = RUTA_DEFAULT) -> ConfigProduccion:
    crudo = yaml.safe_load(Path(ruta).read_text())
    estrategias = {}
    for id_, e in crudo["estrategias"].items():
        e = dict(e)
        estrategias[id_] = Estrategia(id=id_, modulo=e.pop("modulo"), modelos=list(e.pop("modelos")),
                                      corte=dict(e.pop("corte")), params=e)
        if estrategias[id_].corte.get("tipo") not in TIPOS_CORTE:
            raise ValueError(f"{id_}: corte {estrategias[id_].corte!r} desconocido")
        envios(estrategias[id_].corte, 100_000)  # falla al leer el yaml, no a mitad de un mes
    if crudo["campeona"] not in estrategias:
        raise ValueError(f"la campeona {crudo['campeona']!r} no está entre las estrategias")
    tiempo = Tiempo(**crudo["tiempo"])
    if not 0 < tiempo.objetivo_uso_s <= tiempo.margen_s <= tiempo.limite_s:
        raise ValueError(f"tiempo incoherente {tiempo}: tiene que ser 0 < objetivo_uso_s ≤ margen_s ≤ limite_s")
    return ConfigProduccion(campeona=crudo["campeona"], estrategias=estrategias, tiempo=tiempo)
