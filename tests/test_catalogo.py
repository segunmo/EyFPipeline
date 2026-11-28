"""Catálogo de modelos con manifiesto y chequeos al cargar (ADR 0010)."""
import pytest

from comun.catalogo import Manifiesto, ModeloInvalido, cargar_modelo, publicar_modelo
from comun.features import FE_VERSION
from comun.huellas import huella_archivo


def _manifiesto(archivo, **cambios):
    base = dict(modelo_id="prueba", version="v1", fe_version=FE_VERSION,
                meses_ajuste=[201903, 201904], semillas=[1977], features=["a", "b"],
                archivos={archivo.name: huella_archivo(archivo)}, params={},
                commit="abc1234", creado="2026-11-28T00:00:00+00:00")
    return Manifiesto(**(base | cambios))


@pytest.fixture
def archivo(tmp_path):
    ruta = tmp_path / "modelo_test_seed_1977.txt"
    ruta.write_bytes(b"un modelo")
    return ruta


def test_manifiesto_ida_y_vuelta(archivo):
    m = _manifiesto(archivo)
    assert Manifiesto.desde_json(m.a_json()) == m


def test_cargar_ok(almacenes_tmp, archivo, tmp_path):
    publicar_modelo(almacenes_tmp.modelos, _manifiesto(archivo), {archivo.name: archivo})
    m, rutas = cargar_modelo(almacenes_tmp.modelos, "prueba@v1", tmp_path / "bajado")
    assert m.semillas == [1977]
    assert rutas[archivo.name].read_bytes() == b"un modelo"


def test_huella_distinta(almacenes_tmp, archivo, tmp_path):
    publicar_modelo(almacenes_tmp.modelos, _manifiesto(archivo), {archivo.name: archivo})
    almacenes_tmp.modelos.escribir_bytes(f"catalogo/prueba/v1/{archivo.name}", b"otro modelo")
    with pytest.raises(ModeloInvalido, match="sha256"):
        cargar_modelo(almacenes_tmp.modelos, "prueba@v1", tmp_path / "bajado")


def test_fe_version_distinta(almacenes_tmp, archivo, tmp_path):
    publicar_modelo(almacenes_tmp.modelos, _manifiesto(archivo, fe_version="otra"), {archivo.name: archivo})
    with pytest.raises(ModeloInvalido, match="fe_version"):
        cargar_modelo(almacenes_tmp.modelos, "prueba@v1", tmp_path / "bajado")


def test_mes_2020_en_ajuste(almacenes_tmp, archivo, tmp_path):
    publicar_modelo(almacenes_tmp.modelos, _manifiesto(archivo, meses_ajuste=[201912, 202001]),
                    {archivo.name: archivo})
    with pytest.raises(ModeloInvalido, match="202001"):
        cargar_modelo(almacenes_tmp.modelos, "prueba@v1", tmp_path / "bajado")


def test_no_pisa_versiones(almacenes_tmp, archivo):
    publicar_modelo(almacenes_tmp.modelos, _manifiesto(archivo), {archivo.name: archivo})
    with pytest.raises(FileExistsError):
        publicar_modelo(almacenes_tmp.modelos, _manifiesto(archivo), {archivo.name: archivo})


def test_referencia_mal_escrita(almacenes_tmp, tmp_path):
    with pytest.raises(ValueError, match="@"):
        cargar_modelo(almacenes_tmp.modelos, "prueba", tmp_path)


def test_modelo_inexistente(almacenes_tmp, tmp_path):
    with pytest.raises(ModeloInvalido, match="no existe"):
        cargar_modelo(almacenes_tmp.modelos, "nada@v9", tmp_path)


@pytest.mark.datos
def test_publicar_baseline_real(almacenes_tmp, tmp_path):
    from comun import config
    from fabrica.publicar_baseline import publicar_baseline
    if not config.MODELOS_BASELINE.exists():
        pytest.skip("faltan los modelos del baseline en data/")
    publicar_baseline(almacenes_tmp.modelos, config.MODELOS_BASELINE, "v1")
    m, rutas = cargar_modelo(almacenes_tmp.modelos, "baseline_lgbm@v1", tmp_path / "b")
    assert m.semillas == config.SEMILLAS_FINALES and len(rutas) == 6
    assert m.meses_ajuste == list(range(201903, 201909))
    assert len(m.features) == 762 and "numero_de_cliente" in m.features  # DESVÍO D5
