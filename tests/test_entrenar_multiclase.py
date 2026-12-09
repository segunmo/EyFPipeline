"""Etapa entrenar_multiclase (ADR 0026): entrena, publica mc_lgbm y producción la puede usar."""
import numpy as np
import pytest

from comun import config
from comun.catalogo import cargar_modelo
from fabrica import entrenar_multiclase as e
from fabrica.publicar_base import MESES_AJUSTE
from pipeline.estrategias import cargar_estrategia


def test_entrena_publica_y_se_puede_puntuar(mundo, tmp_path, monkeypatch):
    semillas = config.SEMILLAS_BASE[:2]
    m = e.entrenar_multiclase(mundo.al, "v1", semillas, rondas=3)
    assert m.meses_ajuste == MESES_AJUSTE and m.semillas == semillas
    assert m.params["continua_conservada"] == 0.2 and m.params["peso_baja1"] == 0.5
    # Producción lo carga (sha256, FE conocido, meses de 2019) y lo puntúa con las features del base.
    man, rutas = cargar_modelo(mundo.al.modelos, "mc_lgbm@v1", tmp_path)
    X = np.random.default_rng(config.SEMILLA).normal(size=(50, len(man.features)))
    import pandas as pd
    p = cargar_estrategia("multiclase_lgbm").puntuar(pd.DataFrame(X, columns=man.features),
                                                      {"mc_lgbm@v1": (man, rutas)}, {})
    assert p.shape == (50,) and ((p >= 0) & (p <= 1)).all()
    # Idempotente: publicado, no vuelve a entrenar.
    monkeypatch.setattr(e.comparar, "entrenar", lambda *a, **k: pytest.fail("reentrenó"))
    assert e.entrenar_multiclase(mundo.al, "v1", semillas, rondas=3) == m


def test_retoma_desde_los_checkpoints(mundo, monkeypatch):
    """Si la VM spot se corta después de una semilla, al reintentar no la vuelve a entrenar."""
    semillas = config.SEMILLAS_BASE[:2]
    original = e.comparar.entrenar
    llamadas = []

    def entrenar_y_cortar(meses, receta, semilla, rondas):
        llamadas.append(semilla)
        if len(llamadas) == 2:
            raise RuntimeError("spot")
        return original(meses, receta, semilla, rondas)
    monkeypatch.setattr(e.comparar, "entrenar", entrenar_y_cortar)
    with pytest.raises(RuntimeError, match="spot"):
        e.entrenar_multiclase(mundo.al, "v1", semillas, rondas=3)
    monkeypatch.setattr(e.comparar, "entrenar", lambda *a, **k: (llamadas.append(a[2]), original(*a, **k))[1])
    e.entrenar_multiclase(mundo.al, "v1", semillas, rondas=3)
    assert llamadas == [semillas[0], semillas[1], semillas[1]]


def test_cada_version_tiene_su_receta():
    """ADR 0028: v1 es la receta de T7, v2 la de Optuna (T8)."""
    assert e.RECETAS == {"v1": "multiclase", "v2": "multiclase_optuna"}
    assert e.VERSION_ACTUAL == "v2"


def test_v2_entrena_con_la_receta_de_optuna(mundo, monkeypatch):
    usadas = []
    original = e.comparar.entrenar
    monkeypatch.setattr(e.comparar, "entrenar", lambda meses, receta, *a, **k: (usadas.append(receta), original(meses, receta, *a, **k))[1])
    m = e.entrenar_multiclase(mundo.al, "v2", config.SEMILLAS_BASE[:1], rondas=3)
    assert usadas and all(r["params"]["num_leaves"] == 30 for r in usadas)
    assert m.params["receta"] == "multiclase_optuna" and m.params["continua_conservada"] == pytest.approx(0.1587, abs=1e-4)
    # Sus checkpoints no se mezclan con los de v1.
    assert mundo.al.datos.existe(f"{e.CARPETA}multiclase_optuna_seed{config.SEMILLAS_BASE[0]}.txt")


def test_sin_argumentos_entrena_la_version_actual(monkeypatch):
    """Cloud Batch corre la etapa sin argumentos: tiene que entrenar la versión del ADR vigente."""
    vistas = []
    monkeypatch.setattr(e, "almacenes_desde_entorno", lambda: None)
    monkeypatch.setattr(e, "entrenar_multiclase", lambda al, version, *a, **k: vistas.append(version))
    e.main([])
    assert vistas == [e.VERSION_ACTUAL]
