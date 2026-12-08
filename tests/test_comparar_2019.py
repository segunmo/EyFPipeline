"""Etapa comparar_2019 (T6, T7): candidatos contra el base, 9 semillas, 201903–08 → 201909 y 201910."""
import json

import numpy as np
import pandas as pd

from comun import config
from fabrica import comparar_2019 as c
from fabrica import optuna_multiclase as o


def test_recetas_son_las_de_los_ensambles():
    """referencia/recetas_2019.json tiene que decir lo mismo que los ensamble.json de Pedro."""
    recetas = json.loads(c.RECETAS.read_text())["recetas"]
    for nombre, carpeta in (("base", config.BASE_EQUIPO), ("br", config.BR_EQUIPO)):
        ensamble = json.loads((carpeta / "ensamble.json").read_text())
        for m in ensamble["modelos"]:
            assert {k: v for k, v in m["params"].items() if k != "seed"} == recetas[nombre]["params"]
            assert m["arboles_entrenados"] == recetas[nombre]["rondas"]
        assert sorted(m["seed"] for m in ensamble["modelos"]) == sorted(config.SEMILLAS_BASE)


def test_drift_es_el_base_con_otro_fe():
    """Experimento A (T7): un solo eje cambia respecto del base, el FE."""
    recetas = json.loads(c.RECETAS.read_text())["recetas"]
    base, drift = recetas["base"], recetas["drift"]
    assert drift["fe"] == "equipo-v2-drift" and "fe" not in base
    assert {k: v for k, v in drift.items() if k != "fe"} == base


def test_multiclase_es_el_base_con_otra_forma_de_entrenar():
    """Pieza B (T7): un solo eje cambia respecto del base, cómo se entrena."""
    recetas = json.loads(c.RECETAS.read_text())["recetas"]
    base, multi = recetas["base"], recetas["multiclase"]
    assert multi["entrenamiento"] == {"objetivo": "multiclase", "peso_baja1": 0.5, "continua_conservada": 0.2}
    assert {k: v for k, v in multi.items() if k != "entrenamiento"} == base


def test_multiclase_optuna_es_el_ganador_de_t8():
    """T8: el trial 17 de la etapa optuna_multiclase (resumen.json en el bucket). Mismo modelo de
    referencia (FE) que el base; los params que Optuna no buscó quedan como en el base."""
    recetas = json.loads(c.RECETAS.read_text())["recetas"]
    base, opt = recetas["base"], recetas["multiclase_optuna"]
    assert (opt["estudio"], opt["trial"], opt["rondas"]) == ("optuna_multiclase", 17, 841)
    assert opt["modelo"] == base["modelo"] and "fe" not in opt
    assert opt["entrenamiento"]["objetivo"] == "multiclase"
    assert opt["params"]["objective"] == "multiclass" and opt["params"]["num_class"] == 3
    buscados = set(o.ESPACIO) | {"objective", "num_class"}
    assert {k: v for k, v in opt["params"].items() if k not in buscados} == \
        {k: v for k, v in base["params"].items() if k not in buscados}


def test_multiclase_submuestrea_continua_y_pesa_baja1():
    clase = pd.Series(["CONTINUA"] * 10_000 + ["BAJA_1"] * 50 + ["BAJA_2"] * 60)
    ent = {"objetivo": "multiclase", "peso_baja1": 0.5, "continua_conservada": 0.2}
    keep, y, w = c.multiclase(clase, ent, config.SEMILLAS_BASE[0])
    assert keep[clase != "CONTINUA"].all()                      # las bajas quedan todas
    assert 0.18 < keep[clase == "CONTINUA"].mean() < 0.22       # ~20 % de los CONTINUA
    assert (np.bincount(y) == [keep[:10_000].sum(), 50, 60]).all()
    assert set(w[y == 1]) == {0.5} and set(w[y != 1]) == {1.0}
    # Determinista por semilla, y otra semilla ve otros CONTINUA.
    assert (c.multiclase(clase, ent, config.SEMILLAS_BASE[0])[0] == keep).all()
    assert not (c.multiclase(clase, ent, config.SEMILLAS_BASE[1])[0] == keep).all()


def test_solo_meses_de_2019():
    assert c.MESES_AJUSTE == list(range(201903, 201909))
    assert (c.MES_SELECCION, c.MES_TEST) == (201909, 201910)


def test_compara_y_reanuda(mundo_br, monkeypatch):
    semillas = config.SEMILLAS_BASE[:2]
    modelos = ["base", "br", "drift", "multiclase"]
    resumen = c.comparar(mundo_br.al, modelos, semillas, rondas=3)
    for nombre in modelos:
        for mes in ("201909", "201910"):
            r = resumen["modelos"][nombre][mes]
            assert set(r["por_semilla"]) == {str(s) for s in semillas}
            assert 0 <= r["ensamble"]["auc"] <= 1 and len(r["ensamble"]["curva"]) == len(c.GRILLA)
    curvas = pd.read_csv(mundo_br.raiz / "datos" / "fabrica" / "comparar_2019" / "curvas.csv")
    assert set(curvas["modelo"]) == set(modelos) and set(curvas["foto_mes"]) == {201909, 201910}
    for nombre in ("br", "drift", "multiclase"):  # bootstrap pareado contra el base
        d = resumen["contra_base"][nombre]["201910"]["ganancia_max"]
        assert d["ic90"][0] <= d["media"] <= d["ic90"][1] and 0 <= d["prob_gana"] <= 1

    # Idempotente: con todos los checkpoints no entrena de nuevo y da el mismo resumen.
    monkeypatch.setattr(c, "entrenar_y_predecir", lambda *a, **k: (_ for _ in ()).throw(AssertionError("reentrenó")))
    assert c.comparar(mundo_br.al, modelos, semillas, rondas=3) == resumen
