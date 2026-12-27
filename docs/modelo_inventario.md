# Modelo para inventario (LightGBM Tweedie)

Evaluación del modelo LightGBM con objetivo Tweedie a 1 semana vista sobre los mismos datos, variables, productos, periodos y métricas de `src/modelo.py`, generada automáticamente por `src/modelo_inventario.py`.

## 1. Búsqueda en validación

- **Conjunto de datos:** `data/processed/semanal.parquet` (**100** productos; entrenamiento = **7,800** filas, validación = **1,300** filas, prueba = **1,300** filas).
- **Configuración fija:** `objective = tweedie`, `metric = tweedie`, `seed = 42`, `deterministic = true`, early stopping en validación (máximo **2,000** árboles, paciencia **100**).
- **Criterio de selección (solo validación):** menor WAPE entre las combinaciones con sesgo entre **-10%** y **+10%**.

| `tweedie_variance_power` | `num_leaves` | `learning_rate` | Árboles (`best_iteration`) | WAPE (validación) | MAE (validación) | Sesgo (validación) | Cumple `\|sesgo\| <= 10%` |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| 1.2 | 15 | 0.03 | 135 | 59.05% | 102.05 | +8.49% | Sí |
| 1.2 | 15 | 0.1 | 34 | 59.72% | 103.20 | +7.49% | Sí |
| 1.2 | 31 | 0.03 | 106 | 58.82% | 101.65 | +7.19% | Sí |
| 1.2 | 31 | 0.1 | 26 | 60.48% | 104.51 | +8.94% | Sí |
| 1.2 | 63 | 0.03 | 82 | 60.69% | 104.88 | +6.23% | Sí |
| 1.2 | 63 | 0.1 | 28 | 60.55% | 104.64 | +7.12% | Sí |
| 1.5 | 15 | 0.03 | 102 | 57.96% | 100.17 | +4.78% | Sí |
| 1.5 | 15 | 0.1 | 30 | 58.29% | 100.73 | +5.32% | Sí |
| 1.5 | 31 | 0.03 | 87 | 58.25% | 100.66 | +4.75% | Sí |
| 1.5 | 31 | 0.1 | 19 | 58.74% | 101.50 | +3.70% | Sí |
| 1.5 | 63 | 0.03 | 63 | 58.41% | 100.94 | +2.86% | Sí |
| 1.5 | 63 | 0.1 | 21 | 58.41% | 100.95 | +5.19% | Sí |
| 1.8 | 15 | 0.03 | 77 | 56.94% | 98.40 | -0.32% | Sí |
| 1.8 | 15 | 0.1 | 22 | 57.47% | 99.31 | -0.41% | Sí |
| **1.8** | **31** | **0.03** | **63** | **56.53%** | 97.69 | -4.77% | Sí |
| 1.8 | 31 | 0.1 | 17 | 56.64% | 97.89 | -4.97% | Sí |
| 1.8 | 63 | 0.03 | 46 | 57.06% | 98.61 | -8.72% | Sí |
| 1.8 | 63 | 0.1 | 13 | 57.60% | 99.54 | -9.22% | Sí |

## 2. Parámetros elegidos

- `tweedie_variance_power = 1.8`
- `num_leaves = 31`
- `learning_rate = 0.03`
- `num_boost_round = 63`
- En validación: WAPE = **56.53%**, MAE = **97.69**, sesgo = **-4.77%**.

Con estos parámetros fijos se reentrenó una sola vez sobre `entrenamiento + validación` (**9,100** filas) y se evaluó una única vez en `prueba`.

## 3. Resultados en prueba frente a `modelo.py` y la referencia

> **Nota sobre independencia de la evaluación:** el periodo de prueba ya se había consultado previamente al evaluar el primer modelo (`src/modelo.py`), por lo que este resultado es menos independiente que la evaluación inicial.

| Modelo | WAPE (prueba) | MAE (prueba) | Sesgo (prueba) | Semanas con total predicho < vendido |
| --- | ---: | ---: | ---: | ---: |
| Referencia (promedio 4 semanas) | 53.00% | 110.69 | -7.33% | 9 de 13 |
| `modelo.py` (LightGBM `regression_l1`) | 49.48% | 103.34 | -26.55% | 12 de 13 |
| **`modelo_inventario.py` (LightGBM `tweedie`)** | **51.81%** | **108.22** | **-17.36%** | **10 de 13** |

## 4. Archivo generado

- `data/processed/predicciones_inventario.parquet`: columnas `semana`, `stock_code`, `periodo`, `real`, `prediccion` (validación y prueba).
