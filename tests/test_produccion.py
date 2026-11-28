"""El orquestador del mes: argumentos y guarda (los casos de punta a punta están en test_punta_a_punta)."""
from pipeline.produccion import main


def test_main_rechaza_mes_2019():
    assert main(["201912"]) == 2   # 2 = argumento inválido (la guarda de meses); 1 = falló un paso


def test_main_rechaza_mes_mal_escrito():
    assert main(["2020-01"]) == 2
