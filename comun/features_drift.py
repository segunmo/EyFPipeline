"""FE `equipo-v2-drift` (experimento A de T7): el FE del equipo con dos tratamientos de drift.

La idea viene de la estrategia ganadora de la primera competencia (repo de Emmanuel Valdez,
`codigo/modelos/tips_ale_bolano_fe.py`, que sigue los tips de la cátedra). Se toma SOLO el
tratamiento del drift, para cambiar un solo eje respecto del base: mismas columnas, mismos
hiperparámetros, mismas semillas y mismos meses (ceteris paribus).

Qué cambia, antes de calcular lags, deltas y hist_* (así las derivadas heredan el tratamiento):
1. Montos que derivan con la inflación → percentil dentro del mes (`PERCENTIL_MES`).
   Un monto en pesos de marzo no vale lo mismo en octubre (ni en 2020): el árbol aprende cortes
   en pesos que se corren. El percentil del mes compara a cada cliente con los de SU mes.
   - Positivos entre sí en (0, 100], negativos entre sí en [-100, 0), el 0 queda en 0 y el NULL
     queda NULL: se conservan el signo y el "no tiene", que un ranking simple borra.
   - Usa solo las filas de ese mes: no mira ni adelante ni atrás, y en producción se calcula
     igual con el mes que llega.
   - Se aplica sobre el valor YA corregido (los ceros rotos de ZERO_MONTHS ya son NULL).
2. `Visa_fultimo_cierre` y `Master_fultimo_cierre` → valor menos la moda del mes (`CIERRE_MODA`).
   Son "días desde el último cierre": el grupo mayoritario cambia de valor con el calendario
   (moda en 2019: 1, 1, 4, -1, 2, 4, 0, 3). Restando la moda queda el grupo de cierre del
   cliente, comparable entre meses. Reemplaza la corrección del base que pasa a NULL los
   valores <= 0 de 201904 y 201907: en esos meses la moda es -1 y 0, así que esa corrección
   borraba al grupo mayoritario, que no era un dato roto sino el calendario.

Cómo se eligió `PERCENTIL_MES`, solo con 201901–201908 del crudo (no mira 201909 ni 201910, que
son los meses de evaluación): montos (m*, Visa_m*, Master_m*) cuya mediana Y cuyo percentil 75
de los valores positivos crecieron al menos 10 % entre 201901–03 y 201906–08, con al menos 1.000
valores distintos en 201908 (deja afuera listas de precios y límites, donde el percentil solo
agrega ruido). Salen 27. Los de dólares no derivan con la inflación y no entran.

Se usa como features_br: primero `historia_drift` arma la historia tratada y después
`calcular_features_drift` le aplica la lógica SQL del FE base sin volver a corregir.
"""
import duckdb
import pandas as pd

from comun import features as fe
from comun.features import KEYS, field, qi

FE_VERSION = "equipo-v2-drift"

PERCENTIL_MES = (
    'mrentabilidad_annual', 'mpasivos_margen', 'mcaja_ahorro_adicional', 'mcaja_ahorro_dolares',
    'mautoservicio', 'mtarjeta_visa_consumo', 'mtarjeta_master_consumo', 'mpayroll',
    'mcuenta_debitos_automaticos', 'mttarjeta_visa_debitos_automaticos',
    'mttarjeta_master_debitos_automaticos', 'mpagodeservicios', 'mpagomiscuentas',
    'mcajeros_propios_descuentos', 'mtarjeta_visa_descuentos', 'mtransferencias_recibidas',
    'mtransferencias_emitidas', 'mextraccion_autoservicio', 'mcheques_emitidos', 'Master_mpagado',
    'Visa_msaldototal', 'Visa_msaldopesos', 'Visa_mconsumospesos', 'Visa_mpagado',
    'Visa_mpagospesos', 'Visa_mconsumototal', 'Visa_mpagominimo',
)
CIERRE_MODA = fe.CLOSING_COLUMNS  # ('Master_fultimo_cierre', 'Visa_fultimo_cierre')


def _percentil(c: str) -> str:
    """Percentil del valor corregido de `c` dentro de su mes, con signo (ver el docstring).

    cume_dist() = proporción de filas del grupo con valor <= al de la fila (ante empates, todas
    reciben el mismo valor: el determinismo no depende del orden de las filas).
    """
    v = f'c.{qi(c)}'
    return (f'CASE WHEN {v} > 0 THEN 100 * cume_dist() OVER (PARTITION BY c.foto_mes, {v} > 0 ORDER BY {v}) '
            f'WHEN {v} < 0 THEN -100 * cume_dist() OVER (PARTITION BY c.foto_mes, {v} < 0 ORDER BY -{v}) '
            f'WHEN {v} = 0 THEN 0.0 END')


def historia_drift(con: duckdb.DuckDBPyConnection, tabla: str, destino: str = "historia_drift") -> str:
    """Crea la tabla `destino` con la historia corregida y tratada. Devuelve su nombre.

    `tabla`: claves + predictores crudos, todos los meses desde 201901 (como calcular_features).
    """
    fuente, cols = fe._fuente(con, tabla)
    nombres = [c for c, _ in cols]
    faltan = sorted(set(PERCENTIL_MES + CIERRE_MODA) - set(nombres))
    if faltan:
        raise ValueError(f'faltan columnas que el tratamiento de drift necesita: {faltan}')
    # La moda de cada mes, con desempate fijo (el valor más chico): mode() de DuckDB no lo garantiza.
    modas = ' '.join(
        f'LEFT JOIN (SELECT foto_mes, {qi(c)} AS moda FROM (SELECT foto_mes, {qi(c)}, row_number() OVER '
        f'(PARTITION BY foto_mes ORDER BY count(*) DESC, {qi(c)}) AS k FROM {fuente} WHERE {qi(c)} IS NOT NULL '
        f'GROUP BY foto_mes, {qi(c)}) WHERE k = 1) moda_{i} USING (foto_mes)'
        for i, c in enumerate(CIERRE_MODA))
    corregido = ', '.join(
        (f'{field("r", c)} - moda_{CIERRE_MODA.index(c)}.moda' if c in CIERRE_MODA else fe.corrected_expression(c))
        + f' AS {qi(c)}' for c in nombres)
    tratado = ', '.join((f'{_percentil(c)}' if c in PERCENTIL_MES else f'c.{qi(c)}') + f' AS {qi(c)}'
                        for c in nombres)
    con.execute(f'CREATE OR REPLACE TABLE {qi(destino)} AS '
                f'WITH corregido AS (SELECT {corregido} FROM {fuente} r {modas}) '
                f'SELECT {tratado} FROM corregido c ORDER BY foto_mes, numero_de_cliente')
    return destino


def calcular_features_drift(con: duckdb.DuckDBPyConnection, tabla: str, meses: list[int]) -> pd.DataFrame:
    """Features `equipo-v2-drift` de `meses`: las mismas 1.514 columnas del FE base, en el mismo
    orden, ordenadas por (foto_mes, numero_de_cliente). `tabla`: la salida de historia_drift."""
    meses = sorted({fe.sumar_meses(m, 0) for m in meses})
    fuente, cols = fe._fuente(con, tabla)
    numeric = fe._numericas(cols)
    necesarios = fe._verificar_historia(con, tabla, meses)
    # corregir=False: la historia ya viene corregida (corregir otra vez daría vuelta dos veces el
    # signo de mactivos_margen y volvería a anular los cierres <= 0).
    sql = fe._sql_features(fuente, cols, numeric, necesarios, meses, corregir=False)
    df = con.execute(sql).to_arrow_table().to_pandas()
    if df.duplicated(list(KEYS)).any():
        raise ValueError('clave (numero_de_cliente, foto_mes) duplicada en la historia')
    return df
