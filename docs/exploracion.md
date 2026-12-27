# Exploración inicial de `online_retail_II.xlsx`

Análisis exploratorio directo sobre el archivo original `data/raw/online_retail_II.xlsx`, sin modificar ni limpiar los datos.

## 1. Hojas, columnas, tipos y filas

| Hoja | Filas | Columnas |
| --- | ---: | ---: |
| Year 2009-2010 | 525,461 | 8 |
| Year 2010-2011 | 541,910 | 8 |
| **Total combinado** | **1,067,371** | **8** |

### Columnas y tipos en `Year 2009-2010`

| Columna | Tipo (`dtype`) |
| --- | --- |
| `Invoice` | `object` |
| `StockCode` | `object` |
| `Description` | `object` |
| `Quantity` | `int64` |
| `InvoiceDate` | `datetime64[us]` |
| `Price` | `float64` |
| `Customer ID` | `float64` |
| `Country` | `str` |

### Columnas y tipos en `Year 2010-2011`

| Columna | Tipo (`dtype`) |
| --- | --- |
| `Invoice` | `object` |
| `StockCode` | `object` |
| `Description` | `object` |
| `Quantity` | `int64` |
| `InvoiceDate` | `datetime64[us]` |
| `Price` | `float64` |
| `Customer ID` | `float64` |
| `Country` | `str` |

## 2. Valores nulos por columna

### `Year 2009-2010`

| Columna | Nulos | Porcentaje |
| --- | ---: | ---: |
| `Invoice` | 0 | 0.00% |
| `StockCode` | 0 | 0.00% |
| `Description` | 2,928 | 0.56% |
| `Quantity` | 0 | 0.00% |
| `InvoiceDate` | 0 | 0.00% |
| `Price` | 0 | 0.00% |
| `Customer ID` | 107,927 | 20.54% |
| `Country` | 0 | 0.00% |

### `Year 2010-2011`

| Columna | Nulos | Porcentaje |
| --- | ---: | ---: |
| `Invoice` | 0 | 0.00% |
| `StockCode` | 0 | 0.00% |
| `Description` | 1,454 | 0.27% |
| `Quantity` | 0 | 0.00% |
| `InvoiceDate` | 0 | 0.00% |
| `Price` | 0 | 0.00% |
| `Customer ID` | 135,080 | 24.93% |
| `Country` | 0 | 0.00% |

### Total combinado

| Columna | Nulos | Porcentaje |
| --- | ---: | ---: |
| `Invoice` | 0 | 0.00% |
| `StockCode` | 0 | 0.00% |
| `Description` | 4,382 | 0.41% |
| `Quantity` | 0 | 0.00% |
| `InvoiceDate` | 0 | 0.00% |
| `Price` | 0 | 0.00% |
| `Customer ID` | 243,007 | 22.77% |
| `Country` | 0 | 0.00% |

## 3. Filas duplicadas exactas

| Conjunto | Filas duplicadas exactas | Porcentaje |
| --- | ---: | ---: |
| Year 2009-2010 | 6,865 | 1.31% |
| Year 2010-2011 | 5,268 | 0.97% |
| **Total combinado** | **34,335** | **3.22%** |

## 4. Fecha mínima y máxima por hoja (`InvoiceDate`)

| Hoja | Fecha mínima | Fecha máxima |
| --- | --- | --- |
| Year 2009-2010 | 2009-12-01 07:45:00 | 2010-12-09 20:01:00 |
| Year 2010-2011 | 2010-12-01 08:26:00 | 2011-12-09 12:50:00 |
| **Total combinado** | **2009-12-01 07:45:00** | **2011-12-09 12:50:00** |

## 5. Fechas repetidas entre hojas

Comparación entre `Year 2009-2010` y `Year 2010-2011`:

- Días calendario repetidos entre ambas hojas: **8**
- Rango de días repetidos: **2010-12-01** a **2010-12-09**
- Filas en `Year 2009-2010` dentro de esos días: **22,523**
- Filas en `Year 2010-2011` dentro de esos días: **22,523**
- Marcas de fecha y hora exactas repetidas entre ambas hojas: **921**

## 6. Filas con `Quantity <= 0` y `Price <= 0`

| Conjunto | `Quantity <= 0` | `Quantity < 0` | `Quantity == 0` | `Price <= 0` | `Price < 0` | `Price == 0` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Year 2009-2010 | 12,326 (2.35%) | 12,326 | 0 | 3,690 (0.70%) | 3 | 3,687 |
| Year 2010-2011 | 10,624 (1.96%) | 10,624 | 0 | 2,517 (0.46%) | 2 | 2,515 |
| **Total combinado** | 22,950 (2.15%) | 22,950 | 0 | 6,207 (0.58%) | 5 | 6,202 |

## 7. Códigos (`StockCode`) que no parecen productos

Se consideran códigos atípicos aquellos valores de `StockCode` que no siguen el formato estándar de producto de 5 dígitos seguido opcionalmente de letras (`^\d{5}[A-Za-z]*$`).

- Códigos distintos detectados: **62**
- Total de filas con estos códigos: **6,093** (0.57% del total)

| `StockCode` | Filas | Suma de `Quantity` | Descripción de ejemplo |
| --- | ---: | ---: | --- |
| `POST` | 2,122 | 10,108 | POSTAGE |
| `DOT` | 1,446 | 2,938 | DOTCOM POSTAGE |
| `M` | 1,421 | 4,607 | Manual |
| `C2` | 282 | 716 | CARRIAGE |
| `D` | 177 | -2,872 | Discount |
| `S` | 104 | -98 | SAMPLES |
| `BANK CHARGES` | 102 | -42 | Bank Charges |
| `ADJUST` | 67 | 5 | Adjustment by john on 26/01/2010 16 |
| `AMAZONFEE` | 43 | -35 | AMAZON FEE |
| `DCGS0058` | 31 | 43 | MISO PRETTY  GUM |
| `gift_0001_20` | 29 | 53 | Dotcomgiftshop Gift Voucher £20.00 |
| `gift_0001_30` | 29 | 77 | Dotcomgiftshop Gift Voucher £30.00 |
| `DCGSSGIRL` | 25 | 191 | update |
| `DCGSSBOY` | 23 | 87 | update |
| `PADS` | 19 | 17 | PADS TO MATCH ALL CUSHIONS |
| `CRUK` | 16 | -16 | CRUK Commission |
| `gift_0001_10` | 16 | 55 | Dotcomgiftshop Gift Voucher £10.00 |
| `DCGS0076` | 15 | 18 | SUNJAR LED NIGHT NIGHT LIGHT |
| `TEST001` | 15 | 55 | This is a test product. |
| `DCGS0003` | 14 | 6 | BOXED GLASS ASHTRAY |
| `gift_0001_50` | 8 | 19 | Dotcomgiftshop Gift Voucher £50.00 |
| `gift_0001_40` | 7 | 18 | Dotcomgiftshop Gift Voucher £40.00 |
| `B` | 6 | 6 | Adjust bad debt |
| `DCGS0069` | 6 | 0 | OOH LA LA DOGS COLLAR |
| `m` | 5 | 5 | Manual |
| `DCGS0004` | 5 | 2 | HAYNES CAMPER SHOULDER BAG |
| `DCGS0066N` | 4 | 4 | NAVY CUDDLES DOG HOODIE |
| `gift_0001_80` | 4 | 12 | Dotcomgiftshop Gift Voucher £80.00 |
| `DCGS0072` | 4 | 3 | CAT CAMOUFLAGUE COLLAR |
| `ADJUST2` | 3 | 3 | Adjustment by Peter on Jun 25 2010 |

*Se muestran los 30 códigos más frecuentes de un total de 62.*

## 8. 10 productos con más unidades vendidas

Cálculo realizado sobre los datos originales sin filtrar, sumando `Quantity` por `StockCode` (se excluyen filas con `Quantity <= 0` en el ranking de unidades vendidas y se muestra también el neto total para referencia).

| # | `StockCode` | Descripción | Unidades vendidas (`Quantity > 0`) | Unidades netas | Filas |
| ---: | --- | --- | ---: | ---: | ---: |
| 1 | `84077` | WORLD WAR 2 GLIDERS ASSTD DESIGNS | 110,249 | 108,545 | 1,056 |
| 2 | `85123A` | WHITE HANGING HEART T-LIGHT HOLDER | 100,152 | 96,066 | 5,829 |
| 3 | `85099B` | JUMBO BAG RED RETROSPOT | 98,356 | 95,739 | 4,216 |
| 4 | `21212` | PACK OF 72 RETROSPOT CAKE CASES | 96,560 | 95,450 | 3,318 |
| 5 | `22197` | SMALL POPCORN HOLDER | 90,392 | 79,363 | 2,549 |
| 6 | `84879` | ASSORTED COLOUR BIRD ORNAMENT | 81,817 | 80,705 | 2,960 |
| 7 | `23843` | PAPER CRAFT , LITTLE BIRDIE | 80,995 | 0 | 2 |
| 8 | `23166` | MEDIUM CERAMIC TOP STORAGE JAR | 78,033 | 3,539 | 260 |
| 9 | `17003` | BROCADE RING PURSE | 71,440 | 70,700 | 483 |
| 10 | `21977` | PACK OF 60 PINK PAISLEY CAKE CASES | 56,794 | 56,575 | 2,092 |
