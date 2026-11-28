"""Operación local: reset, simular, reprocesar, estado (Task 13)."""
import pytest

from pipeline import ledger, operar
from pipeline.produccion import procesar_mes


@pytest.fixture
def entorno(mundo, monkeypatch):
    for nombre in ("entrada", "datos", "modelos", "salidas"):
        monkeypatch.setenv(f"EYF_{nombre.upper()}", getattr(mundo.al, nombre).raiz)
    monkeypatch.setattr(operar, "leer_config", lambda: mundo.cfg)
    return mundo


def test_reset_vuelve_a_2019(entorno):
    mundo = entorno
    for m in (202001, 202002):
        procesar_mes(m, mundo.al, mundo.cfg, mundo.tmp)
    assert operar.main(["reset", "--si"]) == 0
    assert ledger.ultimo_ok(mundo.al.datos) == 201912
    assert max(mundo.meses_en("historia/crudo/")) == 201912
    assert max(mundo.meses_en("historia/clase/")) == 201912
    assert mundo.al.modelos.listar("catalogo/")            # los modelos siguen
    assert not mundo.al.salidas.listar("output/") and not mundo.al.entrada.listar("input/")
    assert not mundo.al.datos.listar("scores/")


def test_reset_deja_la_clase_de_2019_como_la_siembra(entorno):
    mundo = entorno
    antes = mundo.al.datos.leer_bytes("historia/clase/foto_mes=201911/data.parquet")
    procesar_mes(202001, mundo.al, mundo.cfg, mundo.tmp)   # completa la clase de 201911
    operar.main(["reset", "--si"])
    assert mundo.al.datos.leer_bytes("historia/clase/foto_mes=201911/data.parquet") == antes


def test_simular_local_y_estado(entorno, tmp_path, capsys):
    mundo = entorno
    origen = tmp_path / "sim"
    origen.mkdir()
    for m in (202001, 202002):
        (origen / f"{m}.csv").write_bytes(mundo.al.entrada.leer_bytes(f"input/{m}.csv"))
    mundo.al.entrada.borrar_prefijo("input/")
    assert operar.main(["simular", "--desde", "202001", "--hasta", "202002", "--origen", str(origen)]) == 0
    assert ledger.meses_ok(mundo.al.datos) == [202001, 202002]
    operar.main(["estado"])
    salida = capsys.readouterr().out
    assert "202001" in salida and "ok" in salida


def test_reprocesar(entorno):
    mundo = entorno
    procesar_mes(202001, mundo.al, mundo.cfg, mundo.tmp)
    assert operar.main(["reprocesar", "--mes", "202001"]) == 0
    assert ledger.meses_ok(mundo.al.datos) == [202001]


def test_simular_frena_si_un_mes_queda_en_curso(entorno, tmp_path, capsys):
    """I2: si 202001 quedó en_curso, simular no sigue con 202002 (que fallaría por secuencia)."""
    mundo = entorno
    origen = tmp_path / "sim"
    origen.mkdir()
    for m in (202001, 202002):
        (origen / f"{m}.csv").write_bytes(mundo.al.entrada.leer_bytes(f"input/{m}.csv"))
    ledger.reclamar(mundo.al.datos, 202001, "input/202001.csv")
    assert operar.main(["simular", "--desde", "202001", "--hasta", "202002", "--origen", str(origen)]) == 1
    assert not mundo.al.datos.existe("ledger/202002.json")
    operar.main(["estado"])
    salida = capsys.readouterr().out
    assert "en_curso" in salida and "inicio=" in salida and "reprocesar" in salida


def test_main_sin_archivo_deja_traceback(entorno, capfd):
    """I3: main sale con 1 y deja el error en el log (en Cloud Run es lo único que se ve)."""
    from pipeline.produccion import main
    entorno.al.entrada.borrar("input/202001.csv")
    assert main(["202001"]) == 1
    salida = capfd.readouterr()
    assert "FileNotFoundError" in salida.out + salida.err
