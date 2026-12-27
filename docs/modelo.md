# Modelo de predicción semanal (LightGBM)

Evaluación del modelo LightGBM a 1 semana vista sobre los mismos productos, periodos y métricas de `src/referencia.py`, generada automáticamente por `src/modelo.py`.

## 1. Configuración y selección de hiperparámetros

- **Conjunto de datos:** `data/processed/semanal.parquet` (**100** productos; entrenamiento = **7,800** filas, validación = **1,300** filas, prueba = **1,300** filas).
- **Configuración fija:** `objective = regression_l1`, `seed = 42`, `deterministic = true`, early stopping en validación (máximo **2,000** árboles, paciencia **100**).
- **Postprocesamiento:** predicciones negativas recortadas a `0` (recortes aplicados: **0** en validación y **2** en prueba).

| `num_leaves` | `learning_rate` | Árboles (`best_iteration`) | WAPE (validación) | MAE (validación) | Sesgo (validación) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 15 | 0.03 | 472 | 52.84% | 91.31 | -16.94% |
| 15 | 0.1 | 108 | 53.00% | 91.58 | -17.20% |
| 31 | 0.03 | 194 | 52.86% | 91.35 | -17.45% |
| **31** | **0.1** | **65** | **52.76%** | 91.18 | -18.26% |
| 63 | 0.03 | 203 | 52.93% | 91.46 | -16.59% |
| 63 | 0.1 | 39 | 53.75% | 92.88 | -17.21% |

**Parámetros elegidos (menor WAPE en validación):** `num_leaves = 31`, `learning_rate = 0.1`, `num_boost_round = 65`. Con esta configuración fija se reentrenó una sola vez sobre `entrenamiento + validación` (**9,100** filas) y se evaluó una única vez en `prueba`.

## 2. Resultados frente a la referencia

| Modelo | WAPE (validación) | MAE (validación) | Sesgo (validación) | WAPE (prueba) | MAE (prueba) | Sesgo (prueba) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Referencia (promedio 4 semanas) | 60.82% | 105.11 | +4.27% | 53.00% | 110.69 | -7.33% |
| **LightGBM (`regression_l1`)** | 52.76% | 91.18 | -18.26% | 49.48% | 103.34 | -26.55% |

El modelo LightGBM **supera a la referencia** en ambos periodos: reduce el WAPE en **8.06 puntos porcentuales** en validación (52.76% frente a 60.82%) y en **3.52 puntos porcentuales** en prueba (49.48% frente a 53.00%).

## 3. Importancia de variables (modelo final)

| # | Variable | Ganancia (`gain`) | % Ganancia | Divisiones (`split`) |
| ---: | --- | ---: | ---: | ---: |
| 1 | `promedio_4` | 16,642.88 | 28.32% | 112 |
| 2 | `stock_code` | 16,439.88 | 27.98% | 380 |
| 3 | `ventas_lag_1` | 8,287.36 | 14.10% | 193 |
| 4 | `semana_anio` | 7,253.41 | 12.34% | 328 |
| 5 | `ventas_lag_52` | 2,377.12 | 4.05% | 200 |
| 6 | `ventas_lag_2` | 1,737.89 | 2.96% | 148 |
| 7 | `ventas_lag_3` | 1,456.13 | 2.48% | 135 |
| 8 | `promedio_8` | 1,445.95 | 2.46% | 109 |
| 9 | `desviacion_4` | 1,152.58 | 1.96% | 129 |
| 10 | `ventas_lag_4` | 1,141.06 | 1.94% | 130 |
| 11 | `promedio_13` | 768.20 | 1.31% | 82 |
| 12 | `mes` | 54.97 | 0.09% | 4 |

## 4. Limitaciones

- **Ausencia de variables exógenas:** el modelo solo usa historial de unidades y calendario; no dispone de precios futuros, descuentos, promociones, quiebres de stock ni calendario de festivos.
- **Historial corto para estacionalidad anual:** al contar con 2 años exactos (104 semanas), `ventas_lag_52` es nulo durante el primer año de entrenamiento y solo se observa un ciclo anual previo.
- **Alta variabilidad por pedidos mayoristas:** la tienda incluye compradores mayoristas con picos puntuales difíciles de anticipar únicamente con rezagos semanales, lo que eleva el WAPE y tiende a generar sesgo negativo al optimizar pérdida L1 (mediana condicional).
- **Cobertura limitada:** el modelo cubre los 100 productos de mayor ingreso con ventas en al menos 90% de las semanas de entrenamiento; no incluye productos nuevos ni de demanda intermitente.
