# Feature engineering v4: esquema sin eliminación de variables

`fe_bayesian_ridge_v4.py` conserva todas las columnas originales, derivadas y
flags, incluso las constantes o completamente vacías en entrenamiento. No
calcula el filtro final de varianza ni genera `varianza_y_seleccion.csv`.

Mantiene el tratamiento de fechas y binarias acordado en v3, el piloto,
Bayesian Ridge acotado para los demás numéricos y la exportación del dataset
exclusivamente a Parquet. Se conservan los CSV de diagnóstico y auditoría.

Las columnas sin observaciones en train permanecen sin imputar; no se aprende
su relleno con datos futuros. Las constantes pueden completarse con su valor
observado. Ambas permanecen en el resultado y reciben las transformaciones y
flags correspondientes. Excluir un campo del ajuste de Bayesian Ridge no lo
elimina del esquema final.

## Ejecución

```python
%run ./fe_bayesian_ridge_v4.py
```

Ejecuta piloto y proceso completo. Para solo el piloto, agregar `--pilot-only`.
El ajuste predeterminado sigue siendo marzo–agosto de 2019. Para el entrenamiento
definitivo marzo–octubre:

```python
%run ./fe_bayesian_ridge_v4.py --train-months 201903 201904 201905 201906 201907 201908 201909 201910
```

Ese segundo resultado no debe usarse para evaluar septiembre/octubre como
períodos externos. Las salidas usan carpeta y sufijo `fe_bayesian_ridge_v4`.

`seleccion_columnas.json` se mantiene como manifiesto compatible: contiene todas
las columnas en orden, `columnas_eliminadas: []` y el criterio de no selección.
`esquema_salida.csv` registra sus tipos. El manifiesto incluye claves y target;
el modelo debe guardar su propia lista ordenada de predictores.

## Alcance para producción

Conservar columnas evita cambios causados por su varianza, pero no garantiza
compatibilidad de producción por sí solo. Se requiere:

- Guardar y validar nombres, orden y tipos de los predictores del modelo.
- Reutilizar imputador, scaler, medianas, modas y clasificación de binarias
  ajustados con el entrenamiento definitivo; no reajustarlos cada mes.
- Mantener las reglas de corrección y el mismo cálculo de históricos, con el
  historial disponible del cliente. Procesar únicamente el mes nuevo altera lags
  e históricos respecto del entrenamiento.
- Proveer macros para los meses a scorear. La tabla heredada llega a 202012 y
  el script rechaza meses sin cobertura.
- Detectar cambios del esquema de entrada: una columna ausente no equivale a
  una columna presente con NULL.

Esta v4 sigue siendo el constructor de entrenamiento: cada ejecución ajusta los
artefactos con `--train-months`. No implementa todavía un modo independiente de
scoring mensual que cargue el artefacto guardado. Para modelos entrenados con v3,
hay que seleccionar sus columnas exactas; agregar columnas no cambia la entrada
que esos modelos esperan. Para modelos nuevos, entrenar y scorear con el mismo
contrato de variables de v4.

## Verificación

Desde `Pipeline/FE`:

```powershell
python -m unittest discover -s test -p test_fe_bayesian_ridge_v4.py -v
```

Las pruebas incluyen constantes, columnas totalmente vacías, flags constantes,
conservación de columnas originales y derivadas, métodos de fechas/binarias,
ausencia de aprendizaje con datos futuros y exportación exclusiva a Parquet.
