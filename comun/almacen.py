"""Almacenamiento con una sola interfaz: carpeta local o bucket de GCS.

Todo el pipeline lee y escribe a través de `Almacen`, así el mismo código corre
en la notebook (carpeta) y en la nube (`gs://bucket/prefijo`) sin cambios.
El backend se elige por el prefijo `gs://` de la raíz.

Credenciales de GCS: solo las de entorno (ADC); nunca un JSON en el repo.
Las rutas `rel` siempre son relativas a la raíz y usan `/`.
"""
import os
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from comun import config

# Los temporales de la escritura atómica empiezan así; `listar` los ignora.
_PREFIJO_TMP = ".tmp-"


class _Local:
    """Backend de carpeta local."""

    def __init__(self, raiz):
        self.base = Path(raiz)

    def _ruta(self, rel):
        return self.base / rel

    def existe(self, rel):
        return self._ruta(rel).is_file()

    def leer_bytes(self, rel):
        return self._ruta(rel).read_bytes()

    def escribir_bytes(self, rel, datos):
        # Se escribe a un temporal en la misma carpeta y se renombra: un lector
        # concurrente ve el archivo viejo o el nuevo entero, nunca a medias.
        # os.replace es atómico solo dentro del mismo filesystem, de ahí "misma carpeta".
        ruta = self._ruta(rel)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        tmp = ruta.with_name(f"{_PREFIJO_TMP}{os.getpid()}-{ruta.name}")
        tmp.write_bytes(datos)
        os.replace(tmp, ruta)

    def escribir_si_no_existe(self, rel, datos):
        # Es lo que hace de candado/ledger: solo una corrida gana.
        # El contenido se escribe primero a un temporal y se publica con os.link:
        # es atómico y falla con FileExistsError si el destino existe. Así nunca
        # queda un ledger truncado (que bloquearía el mes) ni un lector ve la mitad.
        ruta = self._ruta(rel)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        tmp = ruta.with_name(f"{_PREFIJO_TMP}{os.getpid()}-{ruta.name}")
        tmp.write_bytes(datos)
        try:
            os.link(tmp, ruta)
        except FileExistsError:
            return False
        finally:
            tmp.unlink(missing_ok=True)
        return True

    def listar(self, prefijo):
        # El prefijo puede cortar a mitad de un nombre ("h/foto"), así que se
        # recorre la carpeta que lo contiene y se filtra por texto.
        if prefijo == "":
            carpeta = self.base  # prefijo vacío = toda la raíz
        elif prefijo.endswith("/"):
            carpeta = self._ruta(prefijo)
        else:
            carpeta = self._ruta(prefijo).parent
        if not carpeta.is_dir():
            return []
        rels = (p.relative_to(self.base).as_posix() for p in carpeta.rglob("*") if p.is_file())
        return sorted(r for r in rels
                      if r.startswith(prefijo) and not Path(r).name.startswith(_PREFIJO_TMP))

    def borrar(self, rel):
        self._ruta(rel).unlink(missing_ok=True)

    def bajar(self, rel, destino):
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self._ruta(rel), destino)
        return destino

    def subir(self, origen, rel):
        self.escribir_bytes(rel, Path(origen).read_bytes())

    def creado(self, rel):
        return datetime.fromtimestamp(self._ruta(rel).stat().st_mtime, tz=timezone.utc)


class _Gs:
    """Backend de GCS. `google.cloud.storage` se importa recién acá: el uso local no lo necesita."""

    def __init__(self, raiz):
        from google.cloud import storage

        bucket, _, prefijo = raiz[len("gs://"):].partition("/")
        self.bucket = storage.Client().bucket(bucket)  # credenciales por defecto (ADC)
        self.prefijo = prefijo.strip("/")

    def _nombre(self, rel):
        return f"{self.prefijo}/{rel}" if self.prefijo else rel

    def _rel(self, nombre):
        return nombre[len(self.prefijo) + 1:] if self.prefijo else nombre

    def existe(self, rel):
        return self.bucket.blob(self._nombre(rel)).exists()

    def leer_bytes(self, rel):
        from google.api_core.exceptions import NotFound

        try:
            return self.bucket.blob(self._nombre(rel)).download_as_bytes()
        except NotFound:
            raise FileNotFoundError(rel) from None  # mismo error que el backend local

    def escribir_bytes(self, rel, datos):
        # Un objeto de GCS se publica entero o no se publica: ya es atómico.
        self.bucket.blob(self._nombre(rel)).upload_from_string(datos)

    def escribir_si_no_existe(self, rel, datos):
        from google.api_core.exceptions import PreconditionFailed

        try:
            # if_generation_match=0: solo crea si el objeto no existe.
            self.bucket.blob(self._nombre(rel)).upload_from_string(datos, if_generation_match=0)
        except PreconditionFailed:
            return False
        return True

    def listar(self, prefijo):
        blobs = self.bucket.client.list_blobs(self.bucket, prefix=self._nombre(prefijo))
        return sorted(self._rel(b.name) for b in blobs)

    def borrar(self, rel):
        blob = self.bucket.blob(self._nombre(rel))
        if blob.exists():
            blob.delete()

    def bajar(self, rel, destino):
        from google.api_core.exceptions import NotFound

        destino.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.bucket.blob(self._nombre(rel)).download_to_filename(str(destino))
        except NotFound:
            raise FileNotFoundError(rel) from None
        return destino

    def subir(self, origen, rel):
        self.bucket.blob(self._nombre(rel)).upload_from_filename(str(origen))

    def creado(self, rel):
        blob = self.bucket.get_blob(self._nombre(rel))
        if blob is None:  # get_blob devuelve None si no existe
            raise FileNotFoundError(rel)
        return blob.time_created  # ya viene con zona horaria UTC


class Almacen:
    """Carpeta local o `gs://bucket[/prefijo]` con los mismos métodos."""

    def __init__(self, raiz: str):
        self.raiz = str(raiz)
        self._b = _Gs(self.raiz) if self.raiz.startswith("gs://") else _Local(self.raiz)

    def existe(self, rel) -> bool:
        return self._b.existe(rel)

    def leer_bytes(self, rel) -> bytes:
        return self._b.leer_bytes(rel)

    def escribir_bytes(self, rel, datos: bytes) -> None:
        """Escritura atómica (sobrescribe)."""
        self._b.escribir_bytes(rel, datos)

    def escribir_si_no_existe(self, rel, datos: bytes) -> bool:
        """Crea el archivo solo si no existía. False si ya estaba (no lo toca)."""
        return self._b.escribir_si_no_existe(rel, datos)

    def listar(self, prefijo: str) -> list[str]:
        """Rutas relativas que empiezan con `prefijo`, ordenadas."""
        return self._b.listar(prefijo)

    def borrar(self, rel) -> None:
        """Borra el archivo; no falla si no existe."""
        self._b.borrar(rel)

    def borrar_prefijo(self, prefijo) -> int:
        """Borra todo lo que empieza con `prefijo` y devuelve cuántos archivos fueron."""
        rels = self.listar(prefijo)
        for rel in rels:
            self.borrar(rel)
        return len(rels)

    def bajar(self, rel, destino: Path) -> Path:
        """Copia el archivo a una ruta local (para que DuckDB/LightGBM lo lean)."""
        return self._b.bajar(rel, Path(destino))

    def subir(self, origen: Path, rel) -> None:
        self._b.subir(Path(origen), rel)

    def creado(self, rel) -> datetime:
        """Momento de creación, con zona horaria UTC."""
        return self._b.creado(rel)


@dataclass
class Almacenes:
    """Los cuatro almacenes del pipeline."""
    entrada: Almacen
    datos: Almacen
    modelos: Almacen
    salidas: Almacen


def almacenes_desde_entorno() -> Almacenes:
    """Cada raíz sale de EYF_ENTRADA/EYF_DATOS/EYF_MODELOS/EYF_SALIDAS; si falta,
    una carpeta bajo work/local (así todo corre en la notebook sin configurar nada)."""
    def uno(variable, carpeta):
        return Almacen(os.environ.get(variable) or str(config.WORK / "local" / carpeta))

    return Almacenes(entrada=uno("EYF_ENTRADA", "entrada"), datos=uno("EYF_DATOS", "datos"),
                     modelos=uno("EYF_MODELOS", "modelos"), salidas=uno("EYF_SALIDAS", "salidas"))
