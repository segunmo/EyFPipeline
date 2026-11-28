"""Tests de las guardas de meses del pipeline (historia, simulación y producción).

Correr: .venv/bin/python -m pytest -q
"""
import pytest

from comun.meses import (
    sumar_meses,
    verificar_mes_historia,
    verificar_mes_produccion,
    verificar_mes_simulacion,
)


def test_sumar_meses():
    assert sumar_meses(201912, 1) == 202001
    assert sumar_meses(202001, -2) == 201911


@pytest.mark.parametrize("f,ok,mal", [
    (verificar_mes_historia, 201912, 202001),
    (verificar_mes_simulacion, 202006, 202007),
    (verificar_mes_simulacion, 202001, 201912),
    (verificar_mes_produccion, 202009, 201912),
    (verificar_mes_produccion, 202007, 202013),
])
def test_guardas(f, ok, mal):
    assert f(ok) == ok
    with pytest.raises(ValueError):
        f(mal)
