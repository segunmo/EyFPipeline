# 0008. Validación mínima + un paso `reparar` que no falla

- Estado: Aceptado
- Fecha: 2026-11-26
- Decidió: el alumno, a propuesta de Claude (diseño: `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md`)

## Contexto

Los archivos de la clase (202007–09) no van a venir iguales a los de 2019–2020. Fallar en vivo por un detalle de formato es peor que puntuar con una columna en nulo.

## Decisión

`validar_entrada` exige solo lo mínimo: el archivo se lee; `numero_de_cliente` existe, no es nulo y no se repite; `foto_mes` coincide con el nombre del archivo (si falta, se toma del nombre); no hay columna de clase; el mes sigue al último procesado. Después, `reparar` detecta anomalías contra el esquema y la historia (columnas faltantes, todas en cero o en nulo, tipos cambiados, rangos nuevos) y aplica una regla de un registro. En el esqueleto, la regla por defecto deja la columna en nulo y lo anota. Las reglas reales (por ejemplo, rellenar con el mes anterior) se definen después. `reparar` nunca falla. Se guardan el crudo tal como llegó y la versión reparada, que es la que lee el FE.

## Alternativas descartadas

Un esquema estricto que falle ante cualquier diferencia: es seguro en teoría, pero puede romper la demo en el minuto 0.

## Consecuencias

Todas las anomalías y lo que se hizo con cada una van al reporte. Una regla nueva es una función más en el registro, sin tocar el FE ni los modelos.
