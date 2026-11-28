"""Reconstrucción de clase_ternaria (BAJA_1 / BAJA_2 / CONTINUA) por presencia del cliente.

Se usa en la siembra de 2019 y en cada mes de producción: la clase de un cliente en el mes t
depende solo de si aparece en t+1 y en t+2 (meses de calendario).
"""
import numpy as np
import pandas as pd

from comun.meses import sumar_meses


def _indice(foto_mes: pd.Series) -> np.ndarray:
    """yyyymm -> número de mes consecutivo (cruza años sin huecos artificiales)."""
    f = foto_mes.to_numpy(dtype="int64")
    return (f // 100) * 12 + f % 100 - 1


def clase_ternaria(claves: pd.DataFrame, ultimo_mes: int) -> pd.DataFrame:
    """Devuelve numero_de_cliente, foto_mes, clase_ternaria, ordenado por (foto_mes, cliente).

    `claves` trae las columnas numero_de_cliente y foto_mes de TODOS los meses conocidos.
    - BAJA_1: no está en t+1.  BAJA_2: está en t+1 y no en t+2.  CONTINUA: está en ambos.
    - Si t+1 > ultimo_mes todo es nulo (no se sabe); si t+2 > ultimo_mes solo se puede afirmar
      BAJA_1 (no está en t+1), el resto queda nulo. Un mes sin datos dentro del rango cuenta
      como "no presente".
    """
    k = claves[["numero_de_cliente", "foto_mes"]].sort_values(
        ["foto_mes", "numero_de_cliente"], kind="stable").reset_index(drop=True)
    cli = k["numero_de_cliente"].to_numpy(dtype="int64")
    mes = _indice(k["foto_mes"])
    # Clave compuesta (cliente, mes) en un solo entero para consultar presencia con isin.
    base = int(mes.max()) + 3 if len(mes) else 1
    presentes = cli * base + mes
    en_1 = np.isin(presentes + 1, presentes)
    en_2 = np.isin(presentes + 2, presentes)

    # Índices de t+1 y t+2 del último mes conocido, con la misma aritmética de calendario.
    lim = _indice(pd.Series([ultimo_mes]))[0]
    sabe_1 = mes + 1 <= lim
    sabe_2 = mes + 2 <= lim
    sumar_meses(ultimo_mes, 0)  # levanta ValueError si ultimo_mes no es un yyyymm válido

    clase = np.full(len(k), None, dtype=object)
    clase[sabe_1 & ~en_1] = "BAJA_1"
    clase[sabe_2 & en_1 & ~en_2] = "BAJA_2"
    clase[sabe_2 & en_1 & en_2] = "CONTINUA"
    k["clase_ternaria"] = clase
    return k
