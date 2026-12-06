"""Configuración central: rutas, columnas, ganancia y semillas.

Todo lo que pueda cambiar entre máquinas o entre corridas vive acá, en un solo lugar.
Las rutas son relativas a la raíz del repo (el repo es público: nada de rutas absolutas).
En Google Cloud se apuntan al bucket con variables de entorno, sin tocar el código:
    EYF_DATA=~/buckets/b1/datos  EYF_WORK=~/buckets/b1/work  python -m ...
"""
import os
from pathlib import Path

# --- Rutas -------------------------------------------------------------------
RAIZ = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("EYF_DATA", RAIZ / "data")).expanduser()
# work/ guarda lo pesado que se regenera (predicciones, modelos nuevos). Está en .gitignore.
WORK = Path(os.environ.get("EYF_WORK", RAIZ / "work")).expanduser()
# resultados/ guarda lo chico que SÍ se versiona: tablas agregadas y huellas, nunca filas de clientes.
RESULTADOS = RAIZ / "resultados"

PARQUET_FE = DATA / "features" / "competencia_02_202006_fe.parquet"
MODELOS_BASELINE = DATA / "modelos_baseline_equipo"
MANIFIESTO_BASELINE = RAIZ / "referencia" / "modelos_baseline_equipo_manifiesto.csv"
# El baseline de producción (ADR 0019): FE, 9 modelos y ensamble.json de Pedro, en git (Q6).
BASE_EQUIPO = RAIZ / "experimentos" / "base"
MANIFIESTO_BASE = RAIZ / "referencia" / "modelos_base_manifiesto.csv"
# Bayesian Ridge de Pedro (ADR 0022): 9 LightGBM (trial 27) + el imputador que usa su FE.
BR_EQUIPO = RAIZ / "experimentos" / "bayesian_ridge"
MANIFIESTO_BR = RAIZ / "referencia" / "modelos_br_manifiesto.csv"
# Tipos de columna que vio el FE del equipo: la siembra los fija en vez de inferirlos.
ESQUEMA_ENTRADA = RAIZ / "referencia" / "fe_duckdb" / "reportes_corrida" / "esquema_entrada.csv"
CRUDO = DATA / "competencia_02_crudo.csv.gz"

# --- Columnas ----------------------------------------------------------------
ID = "numero_de_cliente"
MES = "foto_mes"
CLASE = "clase_ternaria"
# El parquet del equipo usa guion bajo (en la Primera Competencia eran BAJA+1 / BAJA+2).
POSITIVOS_MODELO = ("BAJA_1", "BAJA_2")  # el modelo aprende BAJA_1 ∪ BAJA_2 contra CONTINUA
POSITIVO_GANANCIA = "BAJA_2"              # pero la ganancia solo paga los aciertos BAJA_2

# --- Ganancia de la campaña --------------------------------------------------
GANANCIA_ACIERTO = 1_072_500  # estimular a un BAJA_2
COSTO_ESTIMULO = 27_500       # estimular a cualquier otro
# La curva se evalúa cada 500 envíos hasta 15.000, igual que el notebook baseline:
# el corte de agosto (4.500) salió de esta grilla y hay que comparar con la misma.
PASO_ENVIOS = 500
MAX_ENVIOS = 15_000

# --- Semillas ----------------------------------------------------------------
# Las ÚNICAS semillas del repo. Ningún otro archivo escribe un número de semilla a mano.
# Hoy son las del equipo (las del notebook baseline). PUEDEN CAMBIAR más adelante, por ejemplo
# por las semillas propias de cada integrante que pide la materia: cambiarlas es tocar estas líneas.
# DESVÍO D7: ver docs/DESVIOS_BASELINE.md
SEMILLA = 12                                            # Optuna, RF de desarrollo, todo azar "único"
SEMILLAS_FINALES = [1977, 1978, 2000, 2001, 2003, 2007]  # los 6 modelos finales del colaborativo (D8)
# Las 9 del baseline de producción (experimentos/base/, ADR 0019), en el orden de ensamble.json.
# DESVÍO D12: ver docs/DESVIOS_BASELINE.md
SEMILLAS_BASE = [1977, 1978, 2000, 2001, 2003, 2007, 2004, 2005, 2026]
