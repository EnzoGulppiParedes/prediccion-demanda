# Modelo de regresión lineal (Ridge)

Evaluación del modelo lineal Ridge (`scikit-learn`) a 1 semana vista sobre los mismos datos, variables, productos, periodos y métricas de `src/modelo.py`, generada automáticamente por `src/modelo_lineal.py`.

## 1. Búsqueda en validación

- **Conjunto de datos:** `data/processed/semanal.parquet` (**100** productos; entrenamiento = **7,800** filas, validación = **1,300** filas, prueba = **1,300** filas).
- **Preprocesamiento (ajustado solo en entrenamiento de cada etapa):** one-hot para `stock_code`, `semana_anio` y `mes`; imputación por mediana con indicador de faltante y estandarización para las variables numéricas.
- **Postprocesamiento:** predicciones negativas recortadas a `0` (recortes aplicados: **0** en validación y **0** en prueba).

| `alpha` | WAPE (validación) | MAE (validación) | Sesgo (validación) |
| ---: | ---: | ---: | ---: |
| 0.1 | 69.62% | 120.31 | +22.30% |
| 1 | 69.38% | 119.90 | +22.17% |
| 10 | 67.93% | 117.39 | +21.13% |
| 100 | 62.88% | 108.66 | +13.36% |
| **1000** | **57.94%** | 100.13 | +2.24% |

## 2. Parámetro elegido

- **`alpha` elegido (menor WAPE en validación):** `1000` (WAPE = **57.94%**, MAE = **100.13**, sesgo = **+2.24%**).
- Con `alpha = 1000` se reentrenó el pipeline completo una sola vez sobre `entrenamiento + validación` (**9,100** filas) y se evaluó una única vez en `prueba`.

## 3. Resultados en prueba frente a referencia, `modelo.py` y Tweedie

> **Nota sobre independencia de la evaluación:** el periodo de prueba ya se había consultado previamente al evaluar modelos anteriores (`src/modelo.py` y `src/modelo_inventario.py`), por lo que este resultado es menos independiente que la evaluación inicial.

| Modelo | WAPE (prueba) | MAE (prueba) | Sesgo (prueba) | Semanas con total predicho < vendido |
| --- | ---: | ---: | ---: | ---: |
| Referencia (promedio 4 semanas) | 53.00% | 110.69 | -7.33% | 9 de 13 |
| `modelo.py` (LightGBM `regression_l1`) | 49.48% | 103.34 | -26.55% | 12 de 13 |
| `modelo_inventario.py` (LightGBM `tweedie`) | 51.81% | 108.22 | -17.36% | 10 de 13 |
| **`modelo_lineal.py` (Ridge `alpha=1000`)** | **50.64%** | **105.77** | **-9.32%** | **9 de 13** |

## 4. Archivo generado

- `data/processed/predicciones_lineal.parquet`: columnas `semana`, `stock_code`, `periodo`, `real`, `prediccion` (validación y prueba).
