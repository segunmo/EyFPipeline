"""Guarda de meses: el código se niega a usar un mes prohibido.

Reglas (docs/catedra/notas_baseline_colaborativo.md y HANDOFF §3):
- Solo se modela y se decide con 2019.
- 201911 (solo tiene BAJA_1) y 201912 (sin clase) son del "dashboard": no se usan.
- 201910 es el test: solo se mira para la comparación final, nunca para ajustar ni elegir.
- Desde 202001 el crudo solo sirve para simular input/ del pipeline: no entra acá.

Cada lectura declara para qué usa los meses (`uso`), y la guarda valida contra eso.
Así un error de configuración (p. ej. elegir el corte en 201910) falla en vez de pasar en silencio.

Reglas del pipeline (HANDOFF §3; las guardas de abajo las hacen cumplir):
- Historia: la siembra solo escribe 201901–201912 (verificar_mes_historia).
- Simulación: el crudo solo genera input/ de 202001–202006 (verificar_mes_simulacion).
  Lo posterior a 202006 no se toca nunca.
- Producción: acepta meses de 202001 en adelante (verificar_mes_produccion).
"""

PRIMER_MES = 201901
MES_TEST = 201910
MESES_DASHBOARD = (201911, 201912)
PRIMER_MES_PROHIBIDO = 202001
# Último mes que la simulación puede sacar del crudo para input/ (ver docstring).
ULTIMO_MES_SIMULABLE = 202006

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


# --- Guardas del pipeline (las usan la siembra, la simulación y la producción) ---

def _validar_yyyymm(mes) -> int:
    """Convierte `mes` a int y verifica que sea yyyymm con mes 1..12; si no, levanta ValueError."""
    m = int(mes)
    if not (1 <= m % 100 <= 12) or m // 100 < 1:
        raise ValueError(f"{m} no es un mes yyyymm válido (el mes tiene que ser 1..12)")
    return m


def sumar_meses(mes: int, n: int) -> int:
    """Suma `n` meses a `mes` (yyyymm); n puede ser negativo y cruza años.

    Se usa para calcular ventanas de meses (p. ej. los 3 meses de historia de una predicción)
    sin aritmética de yyyymm a mano, que se equivoca al cruzar de año.
    """
    m = _validar_yyyymm(mes)
    indice = (m // 100) * 12 + (m % 100 - 1) + int(n)
    return (indice // 12) * 100 + indice % 12 + 1


def verificar_mes_historia(mes) -> int:
    """Solo 201901–201912: lo que la siembra puede escribir en la historia."""
    m = _validar_yyyymm(mes)
    if not (PRIMER_MES <= m < PRIMER_MES_PROHIBIDO):
        raise ValueError(
            f"{m}: la historia es solo {PRIMER_MES}–{PRIMER_MES_PROHIBIDO - 1}; "
            f"desde {PRIMER_MES_PROHIBIDO} el crudo no se siembra en la historia"
        )
    return m


def verificar_mes_simulacion(mes) -> int:
    """Solo 202001–202006: lo que se puede generar desde el crudo para input/."""
    m = _validar_yyyymm(mes)
    if not (PRIMER_MES_PROHIBIDO <= m <= ULTIMO_MES_SIMULABLE):
        raise ValueError(
            f"{m}: la simulación de input/ es solo {PRIMER_MES_PROHIBIDO}–{ULTIMO_MES_SIMULABLE}; "
            f"lo posterior a {ULTIMO_MES_SIMULABLE} no se toca"
        )
    return m


def verificar_mes_produccion(mes) -> int:
    """yyyymm válido y de 202001 en adelante: los meses que la producción puede puntuar."""
    m = _validar_yyyymm(mes)
    if m < PRIMER_MES_PROHIBIDO:
        raise ValueError(
            f"{m}: producción es desde {PRIMER_MES_PROHIBIDO}; "
            f"los meses anteriores son historia de entrenamiento"
        )
    return m
