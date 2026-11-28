"""Tests del Almacen (backend local; el de GCS no se prueba sin GCP)."""
from datetime import timezone

import pytest

from comun import config
from comun.almacen import Almacen, almacenes_desde_entorno


def test_escribir_si_no_existe_es_una_sola_vez(tmp_path):
    a = Almacen(str(tmp_path))
    assert a.escribir_si_no_existe("ledger/202001.json", b"1") is True
    assert a.escribir_si_no_existe("ledger/202001.json", b"2") is False
    assert a.leer_bytes("ledger/202001.json") == b"1"


def test_listar_y_borrar_prefijo(tmp_path):
    a = Almacen(str(tmp_path))
    for r in ["h/foto_mes=202001/data.parquet", "h/foto_mes=201912/data.parquet", "x/y"]:
        a.escribir_bytes(r, b"z")
    assert a.listar("h/") == ["h/foto_mes=201912/data.parquet", "h/foto_mes=202001/data.parquet"]
    assert a.borrar_prefijo("h/") == 2 and a.listar("h/") == []


def test_almacenes_desde_entorno_usa_work_local(monkeypatch):
    for v in ["EYF_ENTRADA", "EYF_DATOS", "EYF_MODELOS", "EYF_SALIDAS"]:
        monkeypatch.delenv(v, raising=False)
    al = almacenes_desde_entorno()
    for nombre in ["entrada", "datos", "modelos", "salidas"]:
        assert getattr(al, nombre).raiz == str(config.WORK / "local" / nombre)


def test_almacenes_desde_entorno_respeta_variables(monkeypatch, tmp_path):
    monkeypatch.setenv("EYF_MODELOS", str(tmp_path))
    assert almacenes_desde_entorno().modelos.raiz == str(tmp_path)


def test_existe_borrar_y_leer(tmp_path):
    a = Almacen(str(tmp_path))
    assert not a.existe("a/b")
    a.escribir_bytes("a/b", b"1")
    a.escribir_bytes("a/b", b"2")  # sobrescribe
    assert a.existe("a/b") and a.leer_bytes("a/b") == b"2"
    a.borrar("a/b")
    a.borrar("a/b")  # no falla si no existe
    assert not a.existe("a/b")


def test_listar_no_incluye_temporales_ni_prefijo_ajeno(tmp_path):
    a = Almacen(str(tmp_path))
    a.escribir_bytes("h/1", b"z")
    a.escribir_bytes("hh/2", b"z")
    assert a.listar("h/") == ["h/1"]
    assert a.listar("no_existe/") == []


def test_bajar_subir_y_creado(tmp_path):
    a = Almacen(str(tmp_path / "raiz"))
    origen = tmp_path / "o.bin"
    origen.write_bytes(b"xyz")
    a.subir(origen, "d/o.bin")
    destino = a.bajar("d/o.bin", tmp_path / "tmp" / "copia.bin")
    assert destino.read_bytes() == b"xyz"
    c = a.creado("d/o.bin")
    assert c.tzinfo is not None and c.utcoffset() == timezone.utc.utcoffset(None)


def test_listar_prefijo_vacio_lista_toda_la_raiz(tmp_path):
    (tmp_path / "hermano").mkdir()
    (tmp_path / "hermano" / "ajeno").write_bytes(b"z")  # no debe aparecer
    a = Almacen(str(tmp_path / "raiz"))
    a.escribir_bytes("b/2", b"z")
    a.escribir_bytes("a", b"z")
    assert a.listar("") == ["a", "b/2"]


def test_escribir_si_no_existe_no_deja_temporales(tmp_path):
    a = Almacen(str(tmp_path))
    a.escribir_si_no_existe("l/1", b"1")
    a.escribir_si_no_existe("l/1", b"2")
    assert [p.name for p in (tmp_path / "l").iterdir()] == ["1"]


def test_archivo_inexistente_da_filenotfound(tmp_path):
    a = Almacen(str(tmp_path))
    with pytest.raises(FileNotFoundError):
        a.leer_bytes("no/esta")
    with pytest.raises(FileNotFoundError):
        a.creado("no/esta")
