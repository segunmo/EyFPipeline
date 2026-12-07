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


def test_retroactivo_mide_201911_al_cargar_202001(entorno):
    """ADR 0022: con los scores de 201911, el primer mes cargado ya muestra una ganancia real."""
    import io

    import pandas as pd
    mundo = entorno
    assert operar.main(["retroactivo"]) == 0
    assert mundo.meses_en("scores/") == [201911, 201912]
    assert not ledger.meses_ok(mundo.al.datos) and not mundo.al.salidas.listar("output/")
    procesar_mes(202001, mundo.al, mundo.cfg, mundo.tmp)
    maduras = pd.read_parquet(io.BytesIO(mundo.al.datos.leer_bytes("metricas/maduras.parquet")))
    assert set(maduras["foto_mes"]) == {201911}
    assert set(maduras["estrategia"]) == set(mundo.cfg.estrategias)


def test_retroactivo_no_acepta_meses_de_entrenamiento(entorno):
    from pipeline.produccion import puntuar_retroactivo
    with pytest.raises(ValueError, match="entrenar"):
        puntuar_retroactivo(201910, entorno.al, entorno.cfg, entorno.tmp)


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


# --- Modo nube (sin GCP: el almacén es local, se fuerza el modo y se simula el job) ---------

def test_esperar_ledger(almacenes_tmp):
    d = almacenes_tmp.datos
    assert operar.esperar_ledger(d, 202001, intervalo=0, limite=0) == "sin_registro"
    ledger.reclamar(d, 202001, "x")
    assert operar.esperar_ledger(d, 202001, intervalo=0, limite=0) == "en_curso"
    ledger.marcar(d, 202001, "fallido", error="boom")
    assert operar.esperar_ledger(d, 202001, intervalo=0, limite=10) == "fallido"


def test_simular_nube_sube_y_espera_sin_procesar(entorno, tmp_path, monkeypatch):
    mundo = entorno
    origen = tmp_path / "sim"
    origen.mkdir()
    (origen / "202001.csv").write_bytes(mundo.al.entrada.leer_bytes("input/202001.csv"))
    mundo.al.entrada.borrar_prefijo("input/")
    monkeypatch.setattr(operar, "_es_nube", lambda al: True)
    monkeypatch.setattr(operar, "procesar_mes", lambda *a, **k: pytest.fail("en la nube procesa el job"))

    def el_job_termina(datos, mes, **kw):  # lo que haría Cloud Run después del evento
        assert mundo.al.entrada.existe(f"input/{mes}.csv")
        return "ok"
    monkeypatch.setattr(operar, "esperar_ledger", el_job_termina)
    assert operar.main(["simular", "--desde", "202001", "--hasta", "202001", "--origen", str(origen)]) == 0


def test_reprocesar_nube_lanza_el_job(entorno, monkeypatch):
    mundo = entorno
    ledger.reclamar(mundo.al.datos, 202003, "x")
    ledger.marcar(mundo.al.datos, 202003, "fallido")
    monkeypatch.setattr(operar, "_es_nube", lambda al: True)
    monkeypatch.setenv("EYF_JOB", "produccion")
    monkeypatch.setenv("EYF_REGION", "us-central1")
    comandos = []
    monkeypatch.setattr(operar.subprocess, "run", lambda cmd, check: comandos.append(cmd))
    assert operar.main(["reprocesar", "--mes", "202003"]) == 0
    assert not mundo.al.datos.existe("ledger/202003.json")
    assert comandos == [["gcloud", "run", "jobs", "execute", "produccion", "--region", "us-central1",
                         "--args=pipeline.produccion,202003", "--wait"]]


def test_retroactivo_en_la_nube_no_cambia_de_proceso(monkeypatch):
    """Los almacenes gs:// no se pueden pasar a otro proceso (cliente de GCS): en la nube el
    retroactivo corre en el mismo proceso del job de Cloud Run (ADR 0024)."""
    from pipeline import operar
    llamados = []
    monkeypatch.setattr(operar, "_es_nube", lambda al: True)
    monkeypatch.setattr(operar, "leer_config", lambda: None)
    monkeypatch.setattr(operar, "puntuar_retroactivo", lambda mes, *a: llamados.append(mes))
    monkeypatch.setattr(operar, "_en_proceso_nuevo", lambda *a, **k: (_ for _ in ()).throw(AssertionError("cambió de proceso")))
    assert operar.retroactivo(object()) == 0
    assert llamados == [201911, 201912]
