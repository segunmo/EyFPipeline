# **Diseño experimental \| Variables Random Forest para predicción de churn**

# **Objetivo**

Evaluar si representaciones supervisadas obtenidas de modelos Random Forest permiten superar al baseline LightGBM en la performance predictiva del churn. El baseline contiene variables del mes, rezagos 1 y 2 y variaciones (Delta 1 y 2). Target de modelado: BAJA\_1 o BAJA\_2 frente a CONTINUA; la función de ganancia remunera únicamente aciertos BAJA\_2.

# **Variantes a evaluar**

## **1 \| Modelo híbrido árboles \+ regresión logística (adaptación paper)**

**Hipótesis.** La codificación de hojas permite a una regresión logística capturar interacciones no lineales, y el modelo híbrido podría superar el LightGBM baseline en ranking o ganancia.

**Implementación.** Inspirado en He et al. (2014): un modelo de árboles genera identificadores de hojas; se codifica cada combinación árbol–hoja mediante one-hot disperso y se estima una regresión logística regularizada sobre esa representación. Se compara su score directamente con LightGBM; no se replica el aprendizaje online ni la infraestructura del artículo

**Meses.** Selección/ajuste del generador de árboles ajustado en 201903–201905; la regresión logística se estima sobre las hojas de 201906, mes no visto por el generador. Evaluación de desarrollo en 201908 y final en 201910, codificadas con todos los árboles del generador. Para 201910 se reentrena según el calendario común, desplazando generador e híbrido, sin utilizar sus etiquetas.

## **2 \| Distribución y dispersión de probabilidades entre árboles RF**

**Hipótesis.** El desacuerdo entre árboles contiene información predictiva complementaria al score medio y a las variables originales, mejorando la priorización de potenciales bajas.

**Implementación.** Del RF definitivo extraer, por cliente–mes, la media del score de baja, desvío estándar, percentiles P10/P25/P50/P75/P90, rango P90–P10 e IQR. Incorporar estas estadísticas como features adicionales a LightGBM; comparar contra baseline y, opcionalmente, contra baseline \+ score medio para aislar el aporte de la dispersión. 

**Meses.** Optuna RF: entrenamiento 201903–201905 y AUC en 201906; RF definitivo 201903–201906. Estadísticas OOB por fila para 201903–201906 y de todos los árboles para 201907/201908/201910. LightGBM: entrenamiento 201903–201906, validación 201908 y evaluación final 201910\.

## **3 \| Perfiles de hojas RF**

**Hipótesis.** La frecuencia con que distintos atributos aparecen como último split antes de las hojas constituye una representación útil de segmentaciones e interacciones que puede mejorar a LightGBM.

**Implementación.** Para cada cliente–mes, contar la proporción de árboles en los que cada predictor es el atributo del último split antes de la hoja terminal (y una categoría sin split). Agregar esos perfiles al baseline. Evaluar tanto hiperparámetros de LightGBM baseline fijos; y otra versión con LightGBM reoptimizado con Optuna. Utilizar el mismo RF y las mismas matrices de perfiles para ambas versiones.

**Meses.** Optuna RF: 201903–201905 / validación 201906; RF definitivo: 201903–201906. Perfiles OOB en 201903–201906 y perfiles completos en 201907, 201908 y 201910\. LightGBM: entrenamiento 201903–201906, validación 201908; modelo final entrenado con 201903–201908 y test en 201910\.

# **Evaluación y controles comunes**

Comparaciones: mismo universo, target, seis semillas de LightGBM, cantidad de envíos en base a máxima ganancia en agosto para cada caso. Optuna LightGBM selecciona por AUC en 201908; en 201910 se compara ganancia para un corte definido. Reportar diferencias frente al baseline y estabilidad por semilla.

Control de data leakage mediante Out-of-Bag (OOB): Para reducir riesgo de data leakage derivado de utilizar los mismos meses para entrenar Random Forest y LightGBM, las variables RF del período de entrenamiento (201903–201906) se generan mediante el procedimiento Out-of-Bag (OOB). Dado que cada árbol del Random Forest se entrena sobre una muestra bootstrap, para cada observación cliente–mes se utilizan exclusivamente los árboles que no incluyeron esa fila en su entrenamiento. De esta manera, las nuevas variables se calculan a partir de árboles que no utilizaron directamente su etiqueta. Para los meses posteriores se emplean todos los árboles del RF entrenado. Este procedimiento reduce el riesgo de sobreajuste por reutilización de las mismas observaciones, aunque no elimina completamente las dependencias entre registros de un mismo cliente ni garantiza por sí solo la ausencia de información futura.

*Referencia: He et al. (2014), “Practical Lessons from Predicting Clicks on Ads at Facebook”, ADKDD.*