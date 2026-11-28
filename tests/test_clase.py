"""Tests de la reconstrucción de clase_ternaria por presencia de clientes.

Correr: .venv/bin/python -m pytest tests/test_clase.py -q
"""
import duckdb
import pandas as pd
import pytest

from comun import config
from comun.clase import clase_ternaria

REPORTE = config.RAIZ / "referencia/fe_duckdb/reportes_corrida/target_y_filas_por_mes.csv"


def _serie(claves, ultimo_mes):
    c = clase_ternaria(pd.DataFrame(claves), ultimo_mes=ultimo_mes)
    return c.set_index(["numero_de_cliente", "foto_mes"])["clase_ternaria"]


def test_clase_basica():
    # cliente 1: 3 meses seguidos; 2: se va después de 201910; 3: se va después de 201911
    claves = {"numero_de_cliente": [1, 1, 1, 2, 3, 3],
              "foto_mes": [201910, 201911, 201912, 201910, 201910, 201911]}
    c = _serie(claves, 201912)
    assert c[(1, 201910)] == "CONTINUA"
    assert c[(2, 201910)] == "BAJA_1"
    assert c[(3, 201910)] == "BAJA_2"
    assert c[(3, 201911)] == "BAJA_1"     # t+1 conocido, no está
    assert pd.isna(c[(1, 201911)])        # t+2 desconocido y está en t+1
    assert pd.isna(c[(1, 201912)])        # t+1 desconocido


def test_mes_hueco_cuenta_como_ausente_y_cruza_de_anio():
    # 1 está en 201912 y 202002 pero no en 202001: BAJA_1 (calendario, no "siguiente fila")
    claves = {"numero_de_cliente": [1, 1, 2, 2, 2], "foto_mes": [201912, 202002, 201912, 202001, 202002]}
    c = _serie(claves, 202002)
    assert c[(1, 201912)] == "BAJA_1"
    assert c[(2, 201912)] == "CONTINUA"


def test_orden_una_fila_por_clave_y_dtypes():
    claves = pd.DataFrame({"numero_de_cliente": [5, 1, 1], "foto_mes": [201901, 201902, 201901]})
    r = clase_ternaria(claves, ultimo_mes=201903)
    assert list(r.columns) == ["numero_de_cliente", "foto_mes", "clase_ternaria"]
    assert r[["foto_mes", "numero_de_cliente"]].values.tolist() == [[201901, 1], [201901, 5], [201902, 1]]
    assert r["numero_de_cliente"].dtype == claves["numero_de_cliente"].dtype
    assert r["foto_mes"].dtype == claves["foto_mes"].dtype


@pytest.mark.datos
def test_conteos_2019_contra_la_catedra():
    crudo = config.DATA / "competencia_02_crudo.csv.gz"
    if not crudo.exists():
        pytest.skip(f"falta {crudo}")
    claves = duckdb.sql(
        f"SELECT numero_de_cliente, foto_mes FROM read_csv('{crudo}', header=true) "
        "WHERE foto_mes BETWEEN 201901 AND 201912 ORDER BY foto_mes, numero_de_cliente"
    ).df()
    r = clase_ternaria(claves, ultimo_mes=201912)
    obtenido = r.dropna(subset=["clase_ternaria"]).groupby(["foto_mes", "clase_ternaria"]).size()
    ref = pd.read_csv(REPORTE)
    ref = ref[(ref.etapa == "entrada") & ref.foto_mes.between(201901, 201911)]
    # 201911: la referencia tiene BAJA_2/CONTINUA porque conoce 2020; acá solo vale BAJA_1.
    ref = ref[(ref.foto_mes <= 201910) | (ref.clase_ternaria == "BAJA_1")]
    esperado = ref.set_index(["foto_mes", "clase_ternaria"])["registros"]
    assert obtenido.sort_index().to_dict() == esperado.sort_index().to_dict()
    assert r.loc[r.foto_mes == 201912, "clase_ternaria"].isna().all()
