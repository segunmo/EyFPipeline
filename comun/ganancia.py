"""Curva de ganancia y elección del corte de envíos.

La campaña estimula a los k clientes de mayor score. Cada BAJA_2 estimulado suma
GANANCIA_ACIERTO y cualquier otro estimulado resta COSTO_ESTIMULO. La ganancia depende
solo del ORDEN de los scores, no de su escala: por eso un modelo descalibrado (p. ej. con
is_unbalance) puede tener buena ganancia.
"""
import numpy as np

from comun import config


def cortes_envios() -> np.ndarray:
    """0, 500, 1000, ..., 15000: la grilla del notebook baseline."""
    return np.arange(0, config.MAX_ENVIOS + 1, config.PASO_ENVIOS)


def ganancia_acumulada(clase_ternaria, score) -> np.ndarray:
    """g[k] = ganancia de estimular a los k primeros por score (g[0] = 0).

    argsort estable: ante scores empatados gana la fila que viene antes en el orden fijo
    de lectura (foto_mes, numero_de_cliente), así la curva es reproducible.
    """
    es_positivo = np.asarray(clase_ternaria) == config.POSITIVO_GANANCIA
    valor = np.where(es_positivo, config.GANANCIA_ACIERTO, -config.COSTO_ESTIMULO)
    orden = np.argsort(-np.asarray(score, dtype=np.float64), kind="stable")
    return np.r_[0.0, np.cumsum(valor[orden])]


def curva_ganancia(clase_ternaria, score, cortes=None) -> np.ndarray:
    """La ganancia acumulada evaluada en los cortes (por defecto, la grilla de 500)."""
    cortes = cortes_envios() if cortes is None else np.asarray(cortes)
    return ganancia_acumulada(clase_ternaria, score)[cortes]


def elegir_corte(cortes, ganancias) -> tuple[int, float]:
    """(envíos, ganancia) del máximo de la curva. Se usa SOLO con agosto (201908).

    np.argmax devuelve el primer máximo: ante un empate se queda con menos envíos.
    """
    i = int(np.argmax(ganancias))
    return int(cortes[i]), float(ganancias[i])
