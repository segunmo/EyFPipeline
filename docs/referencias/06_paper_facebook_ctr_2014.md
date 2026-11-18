# Paper: *Practical Lessons from Predicting Clicks on Ads at Facebook* (2014)

He, Pan, Jin, Xu, Liu, Xu, Shi, Atallah, Herbrich, Bowers, Quiñonero Candela. ADKDD'14. DOI [10.1145/2648584.2648589](http://dx.doi.org/10.1145/2648584.2648589). El PDF original no se versiona (derechos de autor); buscarlo por el DOI.

> Esto **no es una traducción**: es mi lectura del paper, reorganizada, con los números de las tablas y los que se leen de los gráficos (aproximados, leídos a ojo). La última sección cruza el paper con nuestra competencia; ahí lo que digo son hipótesis, no resultados medidos.

---

## 1. De qué se trata, en una línea

Facebook predice la probabilidad de click (CTR) de un anuncio. El modelo es un **GBDT cuyas hojas se usan como features de una regresión logística online**. Pero el mensaje principal del paper no es la arquitectura. Es la **jerarquía de lo que importa**:

1. **Tener las features correctas** (sobre todo las *históricas* del usuario/anuncio) es lo que más mueve la aguja.
2. **Elegir bien el modelo** (árboles + LR) es lo segundo.
3. Todo lo demás (data freshness, learning rate, sampling) aporta **poco**, aunque a escala Facebook “poco” vale plata.

## 2. Setup y métricas

- Datos: una semana arbitraria del Q4-2013, particionada en train/test, que simula el streaming. Los mismos datos para todos los experimentos (ceteris paribus).
- **No miden ganancia ni revenue**: miden calidad de la predicción, porque quieren aislar el efecto de cada factor del modelo.

### Normalized Entropy (NE)

Es la log loss promedio dividida por la log loss que tendría un modelo “tonto” que predice siempre el CTR medio de train, `p`:

```
NE = [ -1/N Σ ( yᵢ' log pᵢ + (1 - yᵢ') log(1 - pᵢ) ) ]  /  [ -( p log p + (1 - p) log(1 - p) ) ]
```

(con `yᵢ' ∈ {0,1}`; el paper usa etiquetas ±1, que es lo mismo).

- Más bajo = mejor. `1 - NE` es la *Relative Information Gain*.
- **Por qué normalizar:** cuando el CTR base está cerca de 0 o de 1, cualquier modelo tiene log loss baja. Dividir por la entropía base hace comparables datasets con distinta tasa de positivos.
- La NE castiga la mala calibración: si un modelo sobrepredice 2× y lo corregís multiplicando por 0.5, la NE mejora pero el AUC queda igual.

### Calibración

`calibración = CTR promedio predicho / CTR observado` = clicks esperados / clicks reales. El ideal es 1. Para ellos es crítica porque la predicción entra en la subasta: no alcanza con ordenar bien (AUC), **la probabilidad tiene que ser la real** para no sub- ni sobre-entregar anuncios.

Todos los resultados se reportan como NE **relativa** a un modelo de referencia (en general el peor del experimento = 100%).

## 3. El modelo híbrido: árboles como transformación de features

### Idea

Un clasificador lineal necesita ayuda para capturar no linealidades. Hay dos trucos clásicos:
- **Binning** de variables continuas, para que cada bin funcione como categoría (el lineal aprende una función escalonada). El problema es elegir buenos cortes.
- **Tuplas/cruces** de variables, con el producto cartesiano de categorías o *joint binning* de continuas. Explota en cantidad y hay que podar.

Un **GBDT hace las dos cosas solo y de forma supervisada**. Cada árbol se trata como una variable categórica cuyo valor es **la hoja en la que cae la instancia**, y se codifica one-hot. Por ejemplo, con 2 árboles de 3 y 2 hojas, una instancia que cae en la hoja 2 del primero y en la hoja 1 del segundo queda codificada como `[0,1,0, 1,0]`.

Interpretación: cada camino raíz→hoja es una **regla** (conjunción de cortes). La LR aprende **un peso por regla**. El GBDT usa L2-TreeBoost (Friedman): cada árbol modela el residuo de los anteriores.

### Resultado (Tabla 1, NE relativa a “solo árboles”)

| Modelo | NE |
|---|---|
| LR + Trees | **96.58%** |
| LR sola | 99.43% |
| Trees solos | 100% (ref.) |

- LR sola y árboles solos rinden parecido (la LR un poco mejor). **La combinación** da el salto: −3.4% de NE.
- Para dar escala: un experimento típico de feature engineering baja la NE en **décimas** de por ciento. Un 3.4% es enorme.

### Por qué se separan así (motivo operativo)

Entrenar un GBDT de cientos de árboles sobre cientos de millones de filas lleva horas, o más de 24 h en un solo core. La LR, en cambio, se puede actualizar **online** casi en tiempo real. Entonces los árboles se reentrenan cada uno o varios días y la capa lineal se actualiza continuamente.

## 4. Data freshness

**Experimento:** entrenan con un día y evalúan en los 6 días siguientes (Fig. 2).

| Días entre train y test | 0 | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|---|
| LR + Trees (NE rel. ≈) | 95.7 | 95.9 | 95.7 | 95.9 | 96.0 | 96.3 | 96.6 |
| Trees solos (NE rel. ≈) | 99.0 | 99.1 | 98.9 | 99.3 | 99.5 | 99.7 | 100 |

- Los dos modelos se degradan a medida que el test se aleja del train. Pasar de reentrenar semanal a diario mejora la NE en ≈1%.
- La degradación no es estrictamente monótona (el día 2 sale mejor que el 1). Es ruido día a día, y conviene no leer un punto suelto.
- Conclusión de ellos: reentrenar al menos una vez por día y, si se puede, entrenar la capa lineal online.

## 5. Online learning de la capa lineal

Comparan cinco formas de fijar el learning rate del SGD para la LR, todas con hiperparámetros por grid search (Tabla 2):

| Esquema | Fórmula del step | Parámetros óptimos | NE rel. (Fig. 3, ≈) |
|---|---|---|---|
| **Per-coordinate** (AdaGrad-like, de McMahan et al.) | `α / (β + sqrt(Σ gradientes² de esa feature))` | α=0.1, β=1 | **95.1%** (el mejor) |
| Per-weight sqrt | `α / sqrt(n_i)` (n_i = veces que apareció la feature i) | α=0.01 | 95.4% |
| Constante | `α` | α=0.0005 | 95.4% |
| Global | `α / sqrt(t)` | α=0.01 | 96.5% |
| Per-weight | `α / n_i` | α=0.01 | 100% (el peor) |

Lectura:
- **Global falla** porque usa el mismo ritmo de decaimiento para todas las features. Las features raras ven pocas actualizaciones y su rate ya se apagó antes de que converjan.
- **Per-weight (1/n)** arregla el desbalance entre features, pero decae demasiado rápido para todas: frena en un subóptimo.
- **Per-coordinate** adapta el paso a cuánto gradiente acumuló cada feature, y gana.

**LR vs BOPR** (Bayesian Online Probit Regression, el modelo bayesiano de Bing/Microsoft, Tabla 3): BOPR da NE 99.82% relativa a la LR, o sea prácticamente empatan, también en calibración. Era esperable, porque la actualización de la media en BOPR se parece a un SGD per-coordinate cuyo paso depende de la varianza posterior y de cuán “sorprendente” fue la etiqueta.
- A favor de la LR: modelo de la mitad del tamaño (un peso por feature contra media + varianza) y predicción con un solo producto interno.
- A favor de BOPR: da una **distribución predictiva** completa, útil para exploración/explotación (p. ej. Thompson sampling).

## 6. Online data joiner (infraestructura)

Sirve para generar ejemplos etiquetados en tiempo real uniendo el stream de impresiones con el de clicks (por *request ID*).

- **El problema de la etiqueta negativa:** no existe un botón de “no click”. Una impresión se considera negativa si no hubo click **dentro de una ventana de espera**.
  - Una ventana larga implica más memoria de buffer y datos menos frescos.
  - Una ventana corta implica clicks que llegan tarde y quedan como negativos. Se pierde *click coverage*, el CTR empírico queda sesgado para abajo y el modelo subestima.
  - En la práctica el sesgo se puede llevar a décimas de punto con ventanas razonables, y además se puede medir y corregir.
- Implementación: una *HashQueue* (cola FIFO + hash map). Recién cuando vence la ventana se emite el ejemplo etiquetado. El trainer aprende del stream y publica modelos al ranker cada cierto tiempo (loop cerrado).
- **Protección contra anomalías:** si el stream de clicks se corta, el joiner emite casi todo negativo, el modelo aprende CTR≈0 y el sistema deja de mostrar anuncios. Hace falta detectar cambios bruscos en la distribución del stream de entrenamiento y desconectar el trainer cuando los hay.

## 7. Memoria y latencia

### Cantidad de árboles (Fig. 5)

Varían de 1 a 2000 árboles con un máximo de 12 hojas por árbol, para 3 submodelos.
- Casi toda la mejora llega en los **primeros ~500 árboles**. Los últimos 1000 mejoran menos de 0.1%.
- El submodelo 2, con **4× menos datos**, toca su mínimo (NE ≈ 0.939) alrededor de 500 árboles y después **empeora** (≈ 0.943 hacia 2000). Es overfitting: con menos datos, el número óptimo de árboles es menor.

### Importancia de features (Fig. 6 y 7)

Usan *Boosting Feature Importance*: la suma, sobre todos los árboles, de la reducción de error cuadrático lograda en cada split con esa feature (es el `gain` de LightGBM).
- Distribución muy concentrada: de ~430 features, las **top 10 explican ~50%** de la importancia total y las últimas 300 explican menos de 1%.
- Reentrenando con solo las top-n (NE relativa a top 10):

| Top n features | 10 | 20 | 50 | 100 | 200 | 400 |
|---|---|---|---|---|---|---|
| NE rel. ≈ | 100% | 99.0% | 97.9% | 97.5% | 97.2% | 97.1% |

Los rendimientos son decrecientes. Se puede **recortar features agresivamente** perdiendo poco.

### Features históricas vs contextuales (Tabla 4, Fig. 8 y 9)

- **Contextuales:** dependen solo del momento (dispositivo, página actual, hora, día de la semana).
- **Históricas:** dependen de la interacción pasada (CTR del anuncio la semana anterior, CTR promedio del usuario, clicks acumulados).

Lo que encuentran:
- Las **top 10 por importancia son todas históricas**. En el top 20 hay solo 2 contextuales, aunque las históricas son ~75% del total de features. En el top ~100+ la proporción de históricas baja a ≈ 72% y se estabiliza ahí.
- Modelos con un solo tipo de feature (NE relativa a “solo contextuales”):

| Features | NE |
|---|---|
| Todas | 95.65% |
| Solo históricas | 96.32% |
| Solo contextuales | 100% (ref.) |

  Sin las históricas se pierde ~4.5%. Sin las contextuales, menos de 1%.
- Matiz: las contextuales son **indispensables para cold start** (usuario o anuncio nuevo, sin historia).
- Sobre la freshness por tipo (Fig. 9), el paper dice que el modelo de contextuales depende más de la frescura, porque las históricas resumen comportamiento acumulado y son más estables. *Observación propia:* en el gráfico las dos series empeoran parecido en puntos absolutos (≈ 1.2 pts en 6 días). La diferencia de “dependencia” no salta tan clara a la vista.

## 8. Manejar volúmenes enormes de datos

Todo con GBDT de 600 árboles, medido en NE y calibración.

### Subsampling uniforme (Fig. 10)

| Fracción de train | 1% | 10% | 50% | 100% |
|---|---|---|---|---|
| NE rel. ≈ | 100% | 91.4% | 91.0% | 90.9% |
| Calibración ≈ | 112% | 100% | 99.3% | 99.5% |

Con 10% de los datos se pierde ≈1% de NE y la calibración sigue bien. Con 1% se rompen las dos. (El paper menciona también una tasa de 0.001 en el texto, pero el gráfico muestra estas cuatro.)

### Negative downsampling (Fig. 11)

Se queda con todos los positivos y con una fracción `w` de los negativos.

| `w` | 0.0001 | 0.001 | 0.0025 | 0.005 | 0.0075 | 0.01 | **0.025** | 0.05 | 0.075 | 0.1 |
|---|---|---|---|---|---|---|---|---|---|---|
| NE rel. ≈ | 100 | 96.4 | 94.5 | 93.1 | 92.5 | 92.1 | **91.5** | 91.8 | 92.3 | 92.8 |

- La tasa **importa bastante**, y la curva tiene forma de U. El óptimo está en **w = 0.025**.
- Es decir, quedarse con *menos* negativos que 0.1 **mejora** la NE, no solo ahorra cómputo. Por debajo de ~0.01 empieza a faltar información de los negativos.
- La calibración del gráfico queda ≈ 99–100% en todos los casos. Entiendo que se midió **después** de recalibrar (ver abajo); el paper no lo aclara explícitamente.

### Recalibración después del downsampling

Si se entrena con una fracción `w` de negativos, el modelo queda calibrado **para el mundo submuestreado**. Por ejemplo, con CTR real de 0.1% y w = 0.01, el CTR de train pasa a ser ≈ 10%. Para volver a la escala real:

```
q = p / ( p + (1 - p) / w )
```

con `p` = predicción en el espacio submuestreado y `q` = probabilidad corregida.

**De dónde sale** (no está en el paper): al descartar negativos con probabilidad `1 - w`, los odds se multiplican por `1/w`:
`odds_sub = odds_real / w`. Despejando, `odds_real = w · p/(1-p)`, y `q = odds_real / (1 + odds_real)`, que es la fórmula de arriba.
La transformación es **monótona**: no cambia el orden (AUC, lift, top-k) y solo cambia la escala de las probabilidades.

## 9. Conclusiones del paper (resumidas)

- La frescura de los datos importa: conviene reentrenar al menos una vez por día.
- Pasar las features por árboles boosteados mejora mucho a un clasificador lineal. De ahí sale la arquitectura GBDT → LR.
- Para online learning, la LR con learning rate per-coordinate es la mejor y empata con BOPR.
- Hay pocos árboles útiles: el grueso de la ganancia llega antes de ~500, y conviene quedarse con pocos para cuidar memoria y latencia.
- La feature importance del GBDT permite recortar features con poca pérdida.
- Las features históricas valen mucho más que las contextuales, salvo en cold start.
- Submuestrear, sobre todo **solo los negativos**, ahorra datos y hasta mejora el modelo, siempre que se recalibre después.

---

## 10. Qué nos dice para la competencia (hipótesis, no medido)

Las diferencias de contexto que hay que tener presentes: ellos tienen cientos de millones de filas por día y online learning, y nosotros ~1M de filas mensuales en batch. Ellos optimizan NE/calibración, y nosotros **ganancia en pesos sobre un top-k**, que depende sobre todo del **ranking**.

| Lección del paper | Cómo se traduce acá | Estado |
|---|---|---|
| **Las features históricas dominan** | Son nuestros lags y deltas. Coincide con lo que más rindió: lag1, lag2 y diferencias de **todas** las variables (028, +10.5M en B2). El paper es un buen argumento teórico para el video a Michelina y para el examen | Confirmado por nuestros experimentos |
| **Negative downsampling + recalibración** | Nuestro undersampling de negativos (r≈0.1) es lo mismo con `w = r`. Como la transformación es monótona, **no cambia el top-k**. Pero si se corta por probabilidad (`P ≥ 0.025`), hay que cortar sobre `q`, no sobre `p` crudo, o se estimula de más. Cortar por cantidad de envíos evita el problema | Explica en parte la mala calibración del A3; vale verificar si el A3 aplicaba esta corrección |
| **El `w` óptimo es una U, no “cuanto más datos, mejor”** | `w` es un hiperparámetro. En binario ayudó (007), en multiclase no hizo falta (021). Para la Última, barrer `w` (p.ej. 0.05 / 0.1 / 0.2 / 1) con varias semillas | Parcialmente explorado |
| **Ojo:** el `0.025` del paper **no** tiene relación con nuestro punto de equilibrio `p* = 0.025` | Es una coincidencia numérica. Uno es una tasa de muestreo y el otro un umbral de ganancia | — |
| **Freshness: entrenar cerca del mes a predecir** | Es el análogo a decidir cuántos meses de historia usar y si pesar más los recientes. En la Última, con más meses, comparar “ventana corta reciente” vs “toda la historia” en walk-forward real | Por probar en la Última |
| **Menos datos → menos árboles óptimos** | Con pocos meses de train el early stopping/`num_iterations` óptimo es menor. Al cambiar el tamaño del train no reutilizar a ciegas el número de árboles de Optuna | Tener en cuenta |
| **Recorte de features por importancia** | Con lags de todo pasamos a cientos de columnas. Probar quedarse con el top-n por `gain` (y comparar con null importance, H1) para ganar velocidad y quizás estabilidad | No probado |
| **GBDT → hojas → LR** | LightGBM lo hace directo con `predict(..., pred_leaf=True)`. Sería una forma original de stacking, pero dudo que mejore el **ranking**: la mejora del paper se mide en NE, que premia la calibración. Experimento barato si sobra tiempo; verificar que el enunciado lo permita | No probado, prioridad baja |
| **Monitorear anomalías en los datos de entrada** | Es el equivalente a nuestro chequeo de drift (adversarial validation, PSI, aguinaldo en lag2 del 031). Mantenerlo como paso fijo del pipeline de la Última | Hecho en la Primera |
| **Ventana de etiquetado = definición del negativo** | Un BAJA+2 depende de mirar t+2. Es la misma tensión que el *online joiner*: los últimos meses no tienen etiqueta y no se pueden usar para entrenar ni medir | Ya contemplado |
