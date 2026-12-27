# Reporte de limpieza de datos

Resumen generado automáticamente por `src/limpiar.py` a partir de `data/raw/online_retail_II.xlsx` (sin modificar los datos originales).

## 1. Resumen general

| Métrica | Valor |
| --- | ---: |
| Filas iniciales (ambas hojas) | 1,067,371 |
| Filas eliminadas en total | 58,334 (5.47%) |
| Filas finales (`ventas_limpias.parquet`) | 1,009,037 (94.53%) |
| Filas finales sin `Customer ID` (conservadas) | 226,882 (22.49%) |
| Productos únicos (`StockCode`) | 4,717 |
| Rango de fechas | 2009-12-01 07:45:00 a 2011-12-09 12:50:00 |
| Unidades totales | 10,830,166 |
| Ingresos totales | 19,151,519.96 |

## 2. Filas eliminadas por regla

| # | Regla | Filas antes | Filas eliminadas | % sobre inicial | Filas después |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | Solapamiento desde `2010-12-01` en `Year 2009-2010` | 1,067,371 | 22,523 | 2.11% | 1,044,848 |
| 2 | Normalización de `StockCode` (texto, sin espacios, mayúsculas) | 1,044,848 | 0 | 0.00% | 1,044,848 |
| 3 | Eliminar filas con `Price <= 0` | 1,044,848 | 6,029 | 0.56% | 1,038,819 |
| 4 | Eliminar códigos administrativos/no-producto especificados | 1,038,819 | 5,757 | 0.54% | 1,033,062 |
| 5 | Emparejar y eliminar anulaciones con `Customer ID` (6,051 pares) | 1,033,062 | 12,102 | 1.13% | 1,020,960 |
| 6 | Eliminar filas restantes con `Quantity <= 0` | 1,020,960 | 11,923 | 1.12% | 1,009,037 |
| **Total** | **Limpieza completa** | **1,067,371** | **58,334** | **5.47%** | **1,009,037** |

- **Regla 1 (solapamiento):** se verificó que las 22,523 filas desde `2010-12-01` en `Year 2009-2010` son idénticas (como conjunto de registros) a las del mismo rango en `Year 2010-2011` y se eliminaron de la primera hoja.
- **Regla 5 (anulaciones):** se emparejaron **6,051** pares anulación–venta (12,102 filas eliminadas en total).
- No se eliminaron otros duplicados exactos ni filas sin `Customer ID`.

## 3. Códigos no estándar conservados

Códigos de `StockCode` presentes en `ventas_limpias.parquet` que no siguen el patrón estándar de 5 dígitos seguido opcionalmente de letras (`^\d{5}[A-Z]*$`):

- Códigos distintos conservados: **18**
- Filas con estos códigos: **143** (0.01% de las filas finales)

| `StockCode` | Filas | Unidades | Descripción de ejemplo |
| --- | ---: | ---: | --- |
| `DCGS0058` | 30 | 42 | MISO PRETTY  GUM |
| `DCGSSGIRL` | 23 | 92 | GIRLS PARTY BAG |
| `DCGSSBOY` | 21 | 77 | BOYS PARTY BAG |
| `PADS` | 17 | 17 | PADS TO MATCH ALL CUSHIONS |
| `DCGS0076` | 14 | 17 | SUNJAR LED NIGHT NIGHT LIGHT |
| `DCGS0003` | 13 | 13 | BOXED GLASS ASHTRAY |
| `DCGS0069` | 5 | 5 | OOH LA LA DOGS COLLAR |
| `DCGS0004` | 4 | 4 | HAYNES CAMPER SHOULDER BAG |
| `DCGS0072` | 3 | 4 | CAT CAMOUFLAGUE COLLAR |
| `DCGS0066N` | 2 | 2 | NAVY CUDDLES DOG HOODIE |
| `DCGS0068` | 2 | 2 | DOGS NIGHT COLLAR |
| `DCGS0070` | 2 | 2 | CAMOUFLAGE DOG COLLAR |
| `SP1002` | 2 | 5 | KID'S CHALKBOARD/EASEL |
| `DCGS0037` | 1 | 1 | KEY-RING CORKSCREW |
| `DCGS0041` | 1 | 1 | HAYNES MINI-COOPER PLAYING CARDS |
| `DCGS0044` | 1 | 1 | HANDZ-OFF CAR FRESHENER |
| `DCGS0062` | 1 | 1 | ROAD-RAGE CAR FRESHENER |
| `DCGS0075` | 1 | 1 | CAMOUFLAGUE DOG LEAD |

## 4. Archivos generados

| Archivo | Filas | Columnas | Detalle |
| --- | ---: | ---: | --- |
| `data/processed/ventas_limpias.parquet` | 1,009,037 | 8 | Transacciones limpias (4,717 productos) |
| `data/processed/demanda_diaria.parquet` | 527,853 | 4 | `fecha`, `stock_code`, `unidades`, `ingresos` (604 días, 2009-12-01 a 2011-12-09) |
