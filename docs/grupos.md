# Agrupación de productos (K-Means)

Segmentación de los productos a partir del periodo de entrenamiento de `data/processed/semanal.parquet` usando `StandardScaler` y `KMeans`, generada automáticamente por `src/grupos.py`.

## 1. Coeficiente de silueta (`k` de 2 a 6)

| `k` | Silueta |
| ---: | ---: |
| 2 | 0.3677 |
| **3** | **0.3176** |
| 4 | 0.3012 |
| 5 | 0.2857 |
| 6 | 0.2906 |

Se elige **`k = 3`** por interpretación de negocio: separa de forma clara tres comportamientos distintos de demanda (**Con picos**, **Suben a fin de año** y **Estables**), aunque otros valores de `k` obtengan una silueta distinta.

## 2. Tamaño y promedios por grupo (entrenamiento)

| Grupo | Productos | `volumen` | `variabilidad` | `sin_venta` | `pico` | `temporada` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Estables | 60 | 5.32 | 0.81 | 2.86% | 4.36 | 1.28 |
| Suben a fin de año | 24 | 4.38 | 1.05 | 6.57% | 5.30 | 1.52 |
| Con picos | 16 | 4.07 | 1.84 | 5.05% | 12.04 | 1.01 |

- **`volumen`**: $\ln(1 + \text{promedio semanal de unidades})$.
- **`variabilidad`**: desviación estándar muestral dividida por el promedio semanal.
- **`sin_venta`**: proporción de semanas en cero durante entrenamiento.
- **`pico`**: máximo semanal dividido por el promedio semanal.
- **`temporada`**: promedio de semanas de septiembre a noviembre dividido por el promedio general.

## 3. Desempeño en prueba por grupo

### WAPE en prueba

| Grupo | Productos | Referencia (4 sem.) | LightGBM (`modelo.py`) | LightGBM Tweedie | Regresión lineal (Ridge) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Estables | 60 | 50.55% | 47.46% | 49.83% | 47.61% |
| Suben a fin de año | 24 | 59.18% | 55.42% | 55.40% | 56.56% |
| Con picos | 16 | 77.62% | 66.64% | 77.39% | 87.99% |

### Sesgo en prueba

| Grupo | Productos | Referencia (4 sem.) | LightGBM (`modelo.py`) | LightGBM Tweedie | Regresión lineal (Ridge) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Estables | 60 | -6.28% | -24.86% | -17.72% | -9.29% |
| Suben a fin de año | 24 | -13.13% | -32.49% | -20.71% | -14.80% |
| Con picos | 16 | -5.70% | -37.26% | +2.73% | +11.16% |

## 4. Archivo generado

- `data/processed/grupos.parquet`: columnas `stock_code`, `grupo`, `volumen`, `variabilidad`, `sin_venta`, `pico`, `temporada`.
