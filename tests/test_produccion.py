"""El orquestador del mes: argumentos y guarda (los casos de punta a punta están en test_punta_a_punta)."""
from pipeline.produccion import main


def test_main_rechaza_mes_2019():
    assert main(["201912"]) == 2   # 2 = argumento inválido (la guarda de meses); 1 = falló un paso


def test_main_rechaza_mes_mal_escrito():
    assert main(["2020-01"]) == 2


def test_main_pasa_el_flag_del_evento(monkeypatch):
    """El workflow lanza `pipeline.produccion <mes> --evento`; reprocesar, sin el flag."""
    import pipeline.produccion as p
    vistos = []
    monkeypatch.setattr(p, "procesar_mes", lambda mes, al, cfg, trabajo, desde_evento=False: vistos.append((mes, desde_evento)))
    monkeypatch.setattr(p, "almacenes_desde_entorno", lambda: None)
    assert main(["202001", "--evento"]) == 0 and main(["202002"]) == 0
    assert vistos == [(202001, True), (202002, False)]
    assert main(["202001", "--otra"]) == 2
