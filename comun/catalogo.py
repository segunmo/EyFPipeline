"""Catálogo de modelos: cada modelo publicado lleva un manifiesto, y se verifica al cargar (ADR 0010).

Layout en el almacén de modelos:
    catalogo/<modelo_id>/<version>/manifest.json
    catalogo/<modelo_id>/<version>/<archivos del modelo>

Por qué el manifiesto: producción no puede "darse cuenta" de que un modelo se entrenó con otras
features o con meses prohibidos. El manifiesto lo dice, y cargar_modelo se niega a usarlo si:
- algún archivo no tiene el sha256 publicado (alguien lo pisó o se corrompió),
- su fe_version no es uno de los FE que producción sabe calcular (FES; ADR 0022),
- algún mes de ajuste no es de 2019 (regla de la consigna).
Las versiones no se pisan: un modelo nuevo es una versión nueva.
"""
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from comun.almacen import Almacen
from comun import features, features_br
from comun.huellas import huella_archivo
from comun.meses import verificar_mes_historia


# Los FE que producción sabe calcular (ADR 0022) → el archivo extra que necesitan del modelo
# (None si no necesitan ninguno). Un modelo con otro fe_version no se carga.
FES = {features.FE_VERSION: None, features_br.FE_VERSION: features_br.ARCHIVO_IMPUTADOR}


class ModeloInvalido(Exception):
    """El modelo no se puede usar en producción; el mes falla."""


@dataclass
class Manifiesto:
    modelo_id: str
    version: str
    fe_version: str
    meses_ajuste: list[int]
    semillas: list[int]
    features: list[str]
    archivos: dict[str, str]   # nombre de archivo → sha256
    params: dict
    commit: str
    creado: str

    def a_json(self) -> bytes:
        return json.dumps(asdict(self), indent=1).encode()

    @classmethod
    def desde_json(cls, datos: bytes) -> "Manifiesto":
        return cls(**json.loads(datos))


def _carpeta(modelo_id: str, version: str) -> str:
    return f"catalogo/{modelo_id}/{version}/"


def _separar(ref: str) -> tuple[str, str]:
    if ref.count("@") != 1:
        raise ValueError(f"referencia de modelo inválida {ref!r}: tiene que ser <id>@<version>")
    modelo_id, version = ref.split("@")
    return modelo_id, version


def publicar_modelo(modelos: Almacen, manifiesto: Manifiesto, archivos: dict[str, Path]) -> None:
    """Sube los archivos y, al final, el manifiesto. Falla si la versión ya existe."""
    carpeta = _carpeta(manifiesto.modelo_id, manifiesto.version)
    if modelos.listar(carpeta):
        raise FileExistsError(f"{manifiesto.modelo_id}@{manifiesto.version} ya está publicado")
    if set(archivos) != set(manifiesto.archivos):
        raise ValueError("los archivos no coinciden con los del manifiesto")
    for nombre, ruta in archivos.items():
        modelos.subir(Path(ruta), carpeta + nombre)
    # El manifiesto va último: si la subida se corta, no queda una versión "completa" a medias.
    modelos.escribir_bytes(carpeta + "manifest.json", manifiesto.a_json())


def leer_manifiesto(modelos: Almacen, ref: str) -> Manifiesto:
    """El manifiesto de `<id>@<version>`, verificado (FE conocido, meses de 2019), sin bajar archivos."""
    modelo_id, version = _separar(ref)
    carpeta = _carpeta(modelo_id, version)
    if not modelos.existe(carpeta + "manifest.json"):
        raise ModeloInvalido(f"{ref}: no existe en el catálogo")
    m = Manifiesto.desde_json(modelos.leer_bytes(carpeta + "manifest.json"))
    if m.fe_version not in FES:
        raise ModeloInvalido(f"{ref}: fe_version {m.fe_version!r} desconocida (se conocen {sorted(FES)})")
    archivo_fe = FES[m.fe_version]
    if archivo_fe is not None and archivo_fe not in m.archivos:
        raise ModeloInvalido(f"{ref}: el FE {m.fe_version} necesita {archivo_fe} y el modelo no lo trae")
    for mes in m.meses_ajuste:
        try:
            verificar_mes_historia(mes)
        except ValueError as e:
            raise ModeloInvalido(f"{ref}: mes de ajuste {mes} prohibido ({e})") from e
    return m


def bajar_archivo(modelos: Almacen, ref: str, m: Manifiesto, nombre: str, destino: Path) -> Path:
    """Baja un archivo del modelo y verifica su sha256 contra el manifiesto."""
    modelo_id, version = _separar(ref)
    ruta = modelos.bajar(_carpeta(modelo_id, version) + nombre, Path(destino) / modelo_id / version / nombre)
    if huella_archivo(ruta) != m.archivos[nombre]:
        raise ModeloInvalido(f"{ref}: {nombre} no coincide con el sha256 del manifiesto")
    return ruta


def cargar_modelo(modelos: Almacen, ref: str, destino: Path) -> tuple[Manifiesto, dict[str, Path]]:
    """Baja `<id>@<version>` a `destino` y verifica el manifiesto. Devuelve (manifiesto, rutas)."""
    m = leer_manifiesto(modelos, ref)
    return m, {nombre: bajar_archivo(modelos, ref, m, nombre, destino) for nombre in m.archivos}
