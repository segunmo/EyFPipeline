# 0019. Producción usa el FE y los modelos de `experimentos/base/`; todas las estrategias comparten ese FE

- Estado: Aceptado (el alumno lo aprobó el 2026-12-05)
- Fecha: 2026-12-05
- Decidió: el alumno (2026-12-05: FE de Pedro, modelos tal cual, sin v1, corte provisorio, sin test de paridad); Claude propone cómo implementarlo
- Reemplaza: ADR 0011. Modifica: ADR 0009 (cambia qué FE es "el del equipo"; la regla de usarlo tal cual sigue)

> **Nota (2026-12-07):** el ADR 0025 cambia el punto 6: `base_1s` sale, entra `base_9s_prop` (mismo modelo, corte del 3,5 % de los clientes) y el corte de `base_9s` queda fijo en top 4.500.

## Contexto

Pedro dejó un baseline nuevo en `experimentos/base/` (commit `87a473f`): un FE nuevo (`fe_base.py`), 9 LightGBM (`trial7_seed*.txt`) y `ensamble.json`. El alumno decidió:

- **FE:** el de Pedro reemplaza al v1 (`comun/features.py`, `equipo-v1`, 762 columnas).
- **Modelos:** los 9 se usan tal cual. Si hay que corregirlos (determinismo, claves como features), se ve después.
- **v1:** no se mantiene. Puede haber varias estrategias, pero todas usan el mismo FE.
- **Corte de envíos:** no se define todavía. Si hace falta un valor, va uno provisorio y bien marcado.
- **Paridad:** no se hace test contra el parquet de Pedro por ahora.

**El FE de Pedro comparado con el v1:**

| | v1 (`comun/features.py`) | Pedro (`experimentos/base/fe_base.py`) |
|---|---|---|
| Correcciones por mes | `ZERO_MONTHS`, cierres, `chomebanking`, signo de `mactivos_margen` | **iguales** |
| Variables de negocio | no | 6: `c_payrroll` (sic), `m_payroll`, `m_prestamos`, `balance_net`, `ratio_prestamos_payroll`, `ratio_saldo_payroll`, calculadas sobre los valores corregidos |
| Macro | no | 10 indicadores **hardcodeados** de 201901 a 202012, unidos por el mismo `foto_mes`. Un mes sin macro hace fallar el FE |
| Por cada predictor numérico | `lag_1, delta_1, lag_2, delta_2` | lo mismo + `hist_max, hist_min, hist_media, hist_pendiente` (8 en total) |
| Historia de los `hist_*` | — | **toda** la historia del cliente hasta el mes actual inclusive. Ignoran nulos; la pendiente es la de una OLS contra el índice de mes y vale NULL con menos de 2 valores |
| Columnas | 762 | **1.514** (154 originales + 16 nuevas + 168 × 8), en el orden de `ensamble.json` y de los `feature_names` de los modelos |
| Meses necesarios para un mes m | m−2, m−1 y m | **de 201901 a m** |

**Los modelos:** el trial 7 de Optuna, con 1.067 árboles, `max_bin` 31 y 9 semillas, entrenados con 201903–201910. El ensamble es el promedio simple de los 9 (peso 1/9), que es lo que ya hace la estrategia `promedio_lgbm`. Se entrenaron sin `deterministic` ni `force_row_wise`, pero la predicción con un modelo ya entrenado es determinista igual.

## Decisión

1. **Un solo FE, `FE_VERSION = "equipo-v2"`.** `comun/features.py` pasa a ser el port del de Pedro, con la misma lógica SQL y el mismo orden de columnas. Lo usan la siembra, la fábrica y producción. El v1 sale de producción. El colaborativo (entrega A) no cambia: lee su parquet de `data/` con `comun/datos.py`.
2. **Los macro van en `comun/macro.py`**, copiados tal cual de `fe_base.py`. Si llega un mes sin macro, el FE falla con un error claro (el mes queda `fallido`). Hoy cubren hasta 202012.
3. **Los `hist_*` en producción se calculan sobre toda la historia** (`historia/reparado/` desde 201901 hasta m), con la misma ventana que usa Pedro. Para la clase eso son unos 21 meses. Es lo más simple y lo que garantiza que el cálculo sea el del entrenamiento. El costo crece con cada mes: se mide en T2 (local) y en T3 (nube). Si no entra en el presupuesto, la alternativa es guardar agregados por cliente entre meses (un ADR aparte).
4. **El FE verifica que la historia esté completa:** todos los meses desde 201901 hasta m. Si falta un mes del medio, los `hist_*` saldrían distintos sin avisar.
5. **Modelos:** una etapa nueva de la fábrica, `publicar_base`, publica los 9 `.txt` de `experimentos/base/` como `base_lgbm@v1`. Antes verifica cada sha256 contra `referencia/modelos_base_manifiesto.csv`. El manifiesto lleva `fe_version = equipo-v2`, meses de ajuste 201903–201910, las 9 semillas (desde `comun/config.py`) y las 1.514 features de `ensamble.json`.
6. **Estrategias** (`produccion.yaml`): `base_9s` (los 9, campeona) y `base_1s` (solo la semilla 1977, para comparar). Las dos usan el mismo FE y el mismo modelo; cambia un solo eje.
7. **Corte provisorio:** top 4.500, el mismo que tenía el v1, para no cambiar dos cosas a la vez. En `produccion.yaml` va marcado `provisorio: true` y el reporte muestra "corte PROVISORIO (Q3)". El definitivo se fija antes de mirar 2020.
8. **Se retira lo que era solo del v1 en producción:** `fabrica/publicar_baseline.py`, `pipeline/verificar_paridad.py` y los targets `make publicar-baseline`, `make paridad` y `make publicar-baseline-nube`. Los reemplazan `make publicar-base` y `make publicar-base-nube`. Los modelos v1 de `data/modelos_baseline_equipo/` siguen ahí para el colaborativo.
9. **Tests:** sin paridad contra el parquet de Pedro. En cambio: (a) el FE portado da exactamente las columnas de `ensamble.json` sobre el esquema real de 154 columnas (el mundo sintético de los tests); (b) tests chicos de la semántica de `hist_*`, de las sumas y ratios de negocio y de un mes sin macro; (c) los tests de lags y correcciones que ya había.

## Alternativas descartadas

- **Mantener el v1 junto al v2:** el alumno decidió que no. Además, exigía que el catálogo y producción soportaran dos versiones de FE.
- **Agregados `hist_*` incrementales (estado entre meses) desde ahora:** costo constante por mes y suma en la consigna ("estado entre meses"), pero necesita un test de paridad contra el cálculo completo y más código. Queda como optimización si la medición lo pide.
- **Reentrenar los 9 modelos con `deterministic=True`:** el alumno decidió usarlos tal cual por ahora.
- **Corte de 3.286** (el óptimo de octubre del trial con una semilla): se eligió mirando la clase de octubre de ese modelo, así que es retrospectivo. Además, cambiaría el corte al mismo tiempo que el FE y el modelo.

## Consecuencias

- `DESVIOS_BASELINE.md`: se suman los desvíos del baseline nuevo respecto de las notas (D10–D13: FE extendido con macro e historia, meses 201903–201910 sin mes de evaluación limpio, 9 semillas, sin `deterministic`). D5 sigue vigente: `numero_de_cliente` y `foto_mes` son features.
- Cada mes de producción baja toda la historia de 2019–2020 (unos 21 parquet). El tamaño y el tiempo entran en las mediciones de T2 y T3.
- HANDOFF §4.1: el baseline vigente del pipeline es el de `experimentos/base/`. `docs/baseline/` queda como el baseline del colaborativo.
- La simulación y `docs/arquitectura.md` cambian en el paso `features` (lee toda la historia) y en los nombres de los modelos y las estrategias.
- Que los `.txt` estén en git es una excepción ya anotada (Q6). Los modelos nuevos que publique la fábrica van al bucket, no a git.

**Nota (2026-12-06):** el ADR 0023 modifica el punto 1: cada modelo declara su FE y puede haber estrategias con FE distintos (Bayesian Ridge). El resto de este ADR sigue vigente.
