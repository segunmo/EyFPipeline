# Variante 1, brazo opcional: hojas de LightGBM + regresión logística

Es la versión **literal** del paper de He et al. (2014): el generador de árboles es un GBDT (acá, LightGBM) en vez del Random Forest que usa la variante del equipo. Es un brazo de control: sirve para responder **¿importa qué modelo genera las hojas?**

> Estado: **desarrollo corrido una vez (2026-11-18), sin la verificación de determinismo.** Los resultados están en `resultados/v1_rf_lr/desarrollo_*.csv`. Se va a repetir antes de la entrega.

---

## 1. La idea en una figura

```mermaid
flowchart LR
    X["Fila cliente-mes<br/>762 variables"] --> G["LightGBM generador<br/>500 árboles × 12 hojas"]
    G -->|"predict(pred_leaf=True)"| H["Hoja de cada árbol<br/>500 enteros entre 0 y 11"]
    H --> OH["One-hot sparse<br/>500 × 12 = 6.000 columnas<br/>exactamente 500 unos por fila"]
    OH --> LR["Regresión logística L2<br/>un peso por hoja"]
    LR --> P["Probabilidad de baja"]
```

Cada árbol se trata como **una variable categórica** cuyo valor es la hoja donde cae la fila. Ejemplo del paper con 2 árboles (3 y 2 hojas): una fila que cae en la hoja 2 del primero y en la 1 del segundo queda `[0,1,0 | 1,0]`.

Cada hoja es una **regla**: la conjunción de los cortes del camino raíz → hoja, por ejemplo "`ctrx_quarter` < 15 y `mcaja_ahorro` < 1.200 y `cliente_antiguedad` < 24". La LR aprende **un peso por regla**.

## 2. Por qué LightGBM y no RF: la diferencia de fondo

```mermaid
flowchart TB
    subgraph RF["Random Forest: árboles en paralelo"]
        direction LR
        R1["árbol 1"] ~~~ R2["árbol 2"] ~~~ R3["árbol 300"]
    end
    subgraph GB["GBDT: árboles en serie"]
        direction LR
        B1["árbol 1<br/>modela el target"] --> B2["árbol 2<br/>modela el error del 1"] --> B3["árbol 500<br/>modela lo que quedó"]
    end
    RF --> RFn["Cada árbol intenta explicar LO MISMO.<br/>Las hojas se superponen: reglas redundantes"]
    GB --> GBn["Cada árbol explica algo NUEVO.<br/>Las hojas se complementan: reglas distintas"]
```

| | Hojas de RF | Hojas de GBDT (paper) |
|---|---|---|
| Relación entre árboles | redundantes (bootstrap de los mismos datos) | complementarios (cada uno corrige al anterior) |
| Qué hace la LR | repondera reglas muy parecidas: riesgo de sobreajuste | combina reglas distintas |
| Hojas por árbol | ~109 (la que medimos) | 12, como el paper |
| Positivos por hoja en 201906 | ~11 en promedio (128.370 / 109 × 0,98%), pero las hojas más chicas (≥200 filas en 3 meses ≈ 68 en un mes) tienen menos de 1 | ~100 en promedio (128.370 / 12 × 0,98%) |
| Pesos de la LR por cada baja de 201906 | 27.784 / 1.254 ≈ 22 | 6.000 / 1.254 ≈ 5 |

Además, el paper separa generador y LR por un motivo operativo: los árboles se reentrenan cada tanto y la LR se **actualiza con los datos más recientes**. Acá pasa lo mismo: el generador ve 201903–05 y la LR se ajusta en 201906, un mes más cerca de lo que se predice.

## 3. Calendario (el mismo que la variante con RF)

```mermaid
flowchart LR
    subgraph DES["Desarrollo"]
        direction LR
        A["201903–05<br/>ajusta el generador"] --> B["201906<br/>hojas → ajusta la LR"] --> C["201908<br/>elige C y corte<br/>AUC + curva de ganancia"]
    end
    subgraph FIN["Final (meses SIN confirmar)"]
        direction LR
        D["201903–07<br/>generador × 6 semillas"] --> E["201908<br/>LR"] --> F["201910<br/>ganancia al corte de agosto"]
    end
    DES -->|"C y corte fijos"| FIN
```

El diagrama muestra el reparto **"separado"**: la LR se ajusta en un mes que el generador **no vio**. Si usara las hojas de las filas con las que se armaron los árboles, aprendería pesos sobre reglas que ya están ajustadas a esas mismas etiquetas (reuso del train).

**Se corre también el reparto "mismos"** (decisión del alumno, 2026-11-18): generador y LR con 201903–06, el calendario del baseline.

| | Generador | LR | Bajas para la LR | Riesgo |
|---|---|---|---|---|
| separado | 03–05 | 06 | ~1.250 | ninguno de reuso, pero la LR tiene pocos datos |
| mismos | 03–06 | 03–06 | ~5.000 | reuso del train: la LR puede sobreajustar |

El reuso **no infla la evaluación**, porque 201908 no lo ve ninguno de los dos. Si daña, se ve en agosto como peor rendimiento. Con hojas gruesas (12 hojas, ≥200 filas) se espera que dañe poco.

- 201907 no entra en desarrollo: al predecir agosto, el último mes con clase conocida es junio (el BAJA_2 de julio se sabe en septiembre). 201910 solo para el final. 201911–12, nunca.
- Mismo calendario que el brazo RF: así la única diferencia entre los dos híbridos es el generador (ceteris paribus).

## 4. Configuración propuesta (para discutir)

**Generador LightGBM**

| Parámetro | Valor | Por qué |
|---|---|---|
| `num_leaves` | 12 | el máximo de hojas del paper |
| `num_boost_round` | 500 | en el paper casi toda la mejora llega antes de ~500 árboles. **Fijo**: si se eligiera con early stopping en 201906, el generador miraría las etiquetas del mes de la LR |
| `learning_rate` | 0,05 | con 0,005 (la del baseline) 500 árboles chicos no alcanzan a aprender |
| `min_data_in_leaf` | 200 | igual que el RF: hojas con suficientes filas |
| `feature_fraction`, `bagging_fraction`, `bagging_freq` | 0,4 / 0,5 / 1 | dan azar, así las 6 semillas del final generan árboles distintos |
| `max_bin` | 31 | igual que el baseline |
| `deterministic`, `force_row_wise` | True | regla del repo: dos corridas, mismas huellas |
| `seed` | de `comun/config.py` | nunca escrita a mano |
| `is_unbalance` | False | la LR ya se ajusta a la tasa real; no hace falta deformar el generador |

**LR:** la misma que el brazo RF: L2, `lbfgs`, `class_weight=None` y la grilla C ∈ {1e-4, 3e-4, 1e-3, 3e-3, 0,01, 0,03, 0,1, 1}, eligiendo por AUC en 201908.

**Tamaño:** 6.000 columnas y 500 no nulos por fila. En 201906 son 64M no nulos, ≈ 0,8 GB sparse: entra cómodo en 16 GB.

**Costo estimado (sin medir):** el generador, 1–3 min; las hojas, segundos; cada LR, del orden de 10 s. Todo el desarrollo, menos de 10 min.

## 5. Qué se compara

| Brazo | Pregunta que responde |
|---|---|
| LightGBM generador solo (su propio score) | ¿la LR sobre las hojas mejora a los árboles que la alimentan? Es la Tabla 1 del paper |
| **LightGBM hojas + LR** | el brazo |
| RF hojas + LR | ¿importa el generador? Mismas LR, meses y grilla |
| Baseline LGBM del equipo | la referencia común (182 hojas, 2.689 rondas: un generador mucho más fuerte) |

Métricas: AUC, Normalized Entropy, calibración y curva de ganancia (corte en agosto, media de 6 semillas en 201910).

## 6. Qué esperar y por qué

- **Contra su propio generador:** es probable una mejora chica en NE y calibración. La LR reestima todos los pesos de las hojas **juntos** y en un mes más reciente, mientras que el GBDT los fijó de a un árbol por vez. En ranking (AUC, ganancia) la mejora probablemente sea chica.
- **Contra el baseline:** es poco probable que le gane. El baseline usa 2.689 árboles de 182 hojas entrenados con 4 meses; el híbrido, un generador más chico y una LR con un solo mes.
- **Contra el híbrido con RF:** es donde se espera la diferencia más clara, porque las hojas de GBDT no son redundantes.

Cualquiera de estos resultados sirve para la exposición: muestra **qué parte de la mejora del paper viene del generador boosteado y cuál de la LR**.

## 7. Limitaciones

- La LR aprende con un solo mes: unas 1.250 bajas.
- El generador vio otras fotos de los mismos clientes que aparecen en 201906 (la misma limitación que el OOB).
- Las 6 semillas varían solo el generador; la LR con `lbfgs` es determinista.
- Con un solo mes de test, ±3M de ganancia es ruido.
- El paper mide NE en CTR con cientos de millones de filas; acá importa la ganancia sobre un top-k, que depende solo del orden.
