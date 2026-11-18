"""Curva de ganancia de DESARROLLO del baseline en 201908, transcripta del notebook.

Es la salida de la celda 24 de docs/baseline/modelo_baseline.ipynb: el mejor trial (#56)
entrenado con 201903–201906, seed 12, 2689 rondas, y evaluado en 201908.

Por qué se transcribe en vez de recalcularla: los modelos guardados son los FINALES
(201903–201908, D4), que ya vieron agosto. Su ganancia en 201908 es in-sample y no sirve para
elegir el corte ni para comparar en desarrollo. Recalcularla exigiría reentrenar el modelo
de desarrollo, y el alcance acordado es no reentrenar el baseline.

AUC del trial 56 en 201908: 0.9313433571492187 (con early stopping en el mismo 201908,
o sea un poco optimista frente a un modelo que no eligió sus rondas mirando agosto).
"""
AUC_DESARROLLO_201908 = 0.9313433571492187

# envíos -> ganancia en pesos (grilla de 500, como comun.ganancia.cortes_envios)
CURVA_201908 = {
    0: 0, 500: 86_350_000, 1000: 138_600_000, 1500: 161_150_000, 2000: 185_900_000,
    2500: 195_250_000, 3000: 200_200_000, 3500: 202_950_000, 4000: 206_800_000,
    4500: 209_550_000, 5000: 205_700_000, 5500: 200_750_000, 6000: 195_800_000,
    6500: 188_650_000, 7000: 187_000_000, 7500: 178_750_000, 8000: 174_900_000,
    8500: 164_450_000, 9000: 154_000_000, 9500: 142_450_000, 10000: 130_900_000,
    10500: 121_550_000, 11000: 114_400_000, 11500: 106_150_000, 12000: 99_000_000,
    12500: 94_050_000, 13000: 83_600_000, 13500: 73_150_000, 14000: 64_900_000,
    14500: 53_350_000, 15000: 40_700_000,
}
