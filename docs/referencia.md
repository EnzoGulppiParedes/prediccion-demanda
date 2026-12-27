# Predicciones de referencia (semanal)

Evaluación de métodos de referencia a 1 semana vista, generada automáticamente por `src/referencia.py` a partir de `data/processed/demanda_diaria.parquet`.

## 1. Periodos y conjunto semanal

- Semanas descartadas por estar incompletas: `2009-11-30` y `2011-12-05`.
- Criterio de selección de productos (usando solo entrenamiento): ventas en al menos **90%** de las semanas (**397** productos elegibles), tomando los **100** con mayores ingresos.
- Panel completo guardado en `data/processed/semanal.parquet`: **10,400** filas (`semana`, `stock_code`, `unidades`, `periodo`), con **390** semanas sin ventas completadas con `0`.

| Periodo | Primera semana (lunes) | Última semana (lunes) | Semanas | Filas (producto-semana) |
| --- | --- | --- | ---: | ---: |
| entrenamiento | 2009-12-07 | 2011-05-30 | 78 | 7,800 |
| validación | 2011-06-06 | 2011-08-29 | 13 | 1,300 |
| prueba | 2011-09-05 | 2011-11-28 | 13 | 1,300 |
| **Total** | **2009-12-07** | **2011-11-28** | **104** | **10,400** |

## 2. Métricas por método de referencia

Predicciones a 1 semana vista utilizando únicamente datos anteriores a cada semana:

- **WAPE** = $\sum |\text{real} - \text{pred}| / \sum \text{real}$
- **MAE** = promedio de $|\text{real} - \text{pred}|$ (unidades por producto-semana)
- **Sesgo** = $\sum (\text{pred} - \text{real}) / \sum \text{real}$

| Método | WAPE (validación) | MAE (validación) | Sesgo (validación) | WAPE (prueba) | MAE (prueba) | Sesgo (prueba) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Semana anterior | 71.85% | 124.17 | +0.50% | 62.90% | 131.37 | -4.41% |
| **Promedio de las 4 semanas anteriores** | 60.82% | 105.11 | +4.27% | 53.00% | 110.69 | -7.33% |
| Misma semana del año anterior (52 semanas antes) | 91.70% | 158.47 | +28.82% | 79.45% | 165.94 | +27.69% |

## 3. Referencia ganadora en validación

El método con menor WAPE en validación es **Promedio de las 4 semanas anteriores**, con un WAPE de **60.82%** (MAE = **105.11**, sesgo = **+4.27%**). En prueba obtiene un WAPE de **53.00%** (MAE = **110.69**, sesgo = **-7.33%**).
