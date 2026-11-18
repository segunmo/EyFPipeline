"""Guarda de meses: el código se niega a usar un mes prohibido.

Reglas (docs/catedra/notas_baseline_colaborativo.md y HANDOFF §3):
- Solo se modela y se decide con 2019.
- 201911 (solo tiene BAJA_1) y 201912 (sin clase) son del "dashboard": no se usan.
- 201910 es el test: solo se mira para la comparación final, nunca para ajustar ni elegir.
- Desde 202001 el crudo solo sirve para simular input/ del pipeline: no entra acá.

Cada lectura declara para qué usa los meses (`uso`), y la guarda valida contra eso.
Así un error de configuración (p. ej. elegir el corte en 201910) falla en vez de pasar en silencio.
"""

PRIMER_MES = 201901
MES_TEST = 201910
MESES_DASHBOARD = (201911, 201912)
PRIMER_MES_PROHIBIDO = 202001

# ajuste    = entrenar (RF, LR, LightGBM)
# seleccion = elegir hiperparámetros, C, configuración o corte (201908 en el colaborativo)
# test      = la comparación final, una sola vez
USOS = ("ajuste", "seleccion", "test")


def verificar_meses(meses, uso: str) -> list[int]:
    """Devuelve los meses como lista de int si son válidos para `uso`; si no, levanta ValueError."""
    if uso not in USOS:
        raise ValueError(f"uso desconocido: {uso!r}. Tiene que ser uno de {USOS}")
    meses = [int(m) for m in meses]
    if not meses:
        raise ValueError("lista de meses vacía")
    for m in meses:
        if not (1 <= m % 100 <= 12):
            raise ValueError(f"{m} no es un mes yyyymm válido")
        if m >= PRIMER_MES_PROHIBIDO:
            raise ValueError(f"{m}: desde {PRIMER_MES_PROHIBIDO} no se usa para modelar ni decidir")
        if m in MESES_DASHBOARD:
            raise ValueError(f"{m}: 201911 y 201912 no se usan en el colaborativo")
        if m < PRIMER_MES:
            raise ValueError(f"{m}: el dataset empieza en {PRIMER_MES}")
        if m == MES_TEST and uso != "test":
            raise ValueError(f"{m} es el mes de test: no se puede usar para {uso}")
    if uso == "test" and meses != [MES_TEST]:
        raise ValueError(f"el test es solo {MES_TEST}; se pidió {meses}")
    return meses
