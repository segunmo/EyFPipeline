"""Tablas que el reporte calcula leyendo lo que el pipeline ya guardó."""
import pandas as pd
import pytest

from pipeline import reporte_datos as rd


def test_auc_de_baja2_no_premia_a_las_baja1():
    scores = pd.DataFrame({"foto_mes": 202001, "estrategia": "a", "numero_de_cliente": [1, 2, 3, 4],
                           "probabilidad": [0.9, 0.8, 0.2, 0.1], "enviar": 0})
    clase = pd.DataFrame({"foto_mes": 202001, "numero_de_cliente": [4, 3, 2, 1],
                          "clase_ternaria": ["CONTINUA", "CONTINUA", "BAJA_2", "BAJA_1"]})
    t = rd.auc_baja2(scores, clase)
    assert t["auc_baja2"].tolist() == [pytest.approx(2 / 3)]  # la BAJA_1 quedó arriba de la BAJA_2
    sin_madurar = clase.assign(clase_ternaria=[None, "CONTINUA", "BAJA_2", "BAJA_1"])
    assert rd.auc_baja2(scores, sin_madurar).empty


def test_una_tabla_que_falla_no_frena_el_mes():
    maduras = pd.DataFrame({"foto_mes": [202001], "estrategia": ["a"], "auc": [0.9]})
    scores = pd.DataFrame({"foto_mes": [202001], "estrategia": ["a"]})
    t = rd.tablas_del_reporte(None, scores, maduras)  # sin almacenes: no puede leer la clase
    pd.testing.assert_frame_equal(t["maduras"], maduras)
    assert "maduras" in t["no_disponible"]["tabla"].tolist()
