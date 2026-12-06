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


def test_publicar_base_real(almacenes_tmp, tmp_path):
    """Los 9 modelos de experimentos/base/ (están en git) se publican y se cargan con su manifiesto."""
    from comun import config
    from fabrica.publicar_base import publicar_base
    publicar_base(almacenes_tmp.modelos, config.BASE_EQUIPO, "v1")
    m, rutas = cargar_modelo(almacenes_tmp.modelos, "base_lgbm@v1", tmp_path / "b")
    assert m.semillas == config.SEMILLAS_BASE and len(rutas) == 9
    assert m.meses_ajuste == list(range(201903, 201911))                   # DESVÍO D11
    assert len(m.features) == 1514 and "numero_de_cliente" in m.features  # DESVÍO D5


def test_publicar_base_rechaza_un_modelo_cambiado(almacenes_tmp, tmp_path):
    import shutil

    from comun import config
    from fabrica.publicar_base import publicar_base
    copia = tmp_path / "base"
    shutil.copytree(config.BASE_EQUIPO, copia, ignore=shutil.ignore_patterns("*.ipynb"))
    with open(copia / "trial7_seed2026.txt", "a") as f:
        f.write("\n")
    with pytest.raises(ValueError, match="trial7_seed2026.txt"):
        publicar_base(almacenes_tmp.modelos, copia, "v1")


def test_fe_que_necesita_un_archivo_que_el_modelo_no_trae(almacenes_tmp, archivo, tmp_path):
    """Un modelo de Bayesian Ridge sin imputador no sirve: su FE no se puede calcular (ADR 0022)."""
    publicar_modelo(almacenes_tmp.modelos, _manifiesto(archivo, fe_version="bayesian-ridge-v4"),
                    {archivo.name: archivo})
    with pytest.raises(ModeloInvalido, match="imputador.joblib"):
        cargar_modelo(almacenes_tmp.modelos, "prueba@v1", tmp_path / "bajado")


def test_publicar_br_real(almacenes_tmp, tmp_path):
    """Los 9 modelos y el imputador de experimentos/bayesian_ridge/ (en git) se publican y se cargan."""
    from comun import config
    from fabrica.publicar_base import publicar_base
    publicar_base(almacenes_tmp.modelos, config.BR_EQUIPO, "v1", modelo="br")
    m, rutas = cargar_modelo(almacenes_tmp.modelos, "br_lgbm@v1", tmp_path / "b")
    assert m.fe_version == "bayesian-ridge-v4" and len(rutas) == 10 and "imputador.joblib" in rutas
    assert m.semillas == config.SEMILLAS_BASE and m.meses_ajuste == list(range(201903, 201911))
    assert len(m.features) == 3026 and m.params["trial"] == 27


def test_publicar_br_rechaza_un_imputador_cambiado(almacenes_tmp, tmp_path):
    """El imputador es un pickle: solo se publica el que se revisó (su sha256 en referencia/)."""
    import shutil

    from comun import config
    from fabrica.publicar_base import publicar_base
    copia = tmp_path / "br"
    shutil.copytree(config.BR_EQUIPO, copia, ignore=shutil.ignore_patterns("*.ipynb", "diagnostico_fe"))
    with open(copia / "imputador.joblib", "ab") as f:
        f.write(b"\0")
    with pytest.raises(ValueError, match="imputador.joblib"):
        publicar_base(almacenes_tmp.modelos, copia, "v1", modelo="br")
