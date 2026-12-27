# Predicción de demanda

## Objetivo
Predecir la demanda de productos de una tienda online británica y mostrar los resultados en una página web.

Demo publicada: https://enzogulppiparedes.github.io/prediccion-demanda/

## Datos
- Fuente: [Online Retail II (UCI)](https://archive.ics.uci.edu/dataset/502/online+retail+ii), de Daqing Chen.
- Licencia: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- El archivo no se incluye en el repositorio. Descárgalo desde la fuente, descomprímelo y deja `online_retail_II.xlsx` en `data/raw/`.

## Cómo ejecutar
En Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python src\explorar.py
python src\limpiar.py
python src\referencia.py
python src\modelo.py
python src\modelo_inventario.py
python src\modelo_lineal.py
python src\grupos.py
python src\exportar_web.py
```

Para ejecutar o compilar la aplicación web:

```powershell
cd web
npm install
npm run dev
npm run build
```

- `src\explorar.py` lee `data/raw/online_retail_II.xlsx` y genera el reporte en [docs/exploracion.md](docs/exploracion.md).
- `src\limpiar.py` limpia los datos originales, exporta `data/processed/ventas_limpias.parquet` y `data/processed/demanda_diaria.parquet`, y genera el reporte en [docs/limpieza.md](docs/limpieza.md).
- `src\referencia.py` genera el panel semanal `data/processed/semanal.parquet` y evalúa las predicciones de referencia en [docs/referencia.md](docs/referencia.md).
- `src\modelo.py` entrena y evalúa el modelo LightGBM, guarda `data/processed/predicciones.parquet` y genera el reporte en [docs/modelo.md](docs/modelo.md).
- `src\modelo_inventario.py` entrena y evalúa el modelo LightGBM Tweedie para inventario, guarda `data/processed/predicciones_inventario.parquet` y genera el reporte en [docs/modelo_inventario.md](docs/modelo_inventario.md).
- `src\modelo_lineal.py` entrena y evalúa la regresión lineal Ridge, guarda `data/processed/predicciones_lineal.parquet` y genera el reporte en [docs/modelo_lineal.md](docs/modelo_lineal.md).
- `src\grupos.py` agrupa los productos con K-Means sobre entrenamiento, guarda `data/processed/grupos.parquet` y genera el reporte en [docs/grupos.md](docs/grupos.md).
- `src\exportar_web.py` genera `web/public/datos/datos.json` con los resultados de los tres modelos, la referencia y los grupos de productos para la interfaz web en `web/`.

## Estructura
```
data/raw/         Datos originales (no se suben)
data/processed/   Datos limpios (no se suben)
src/              Código (explorar.py, limpiar.py, referencia.py, modelo.py, modelo_inventario.py, modelo_lineal.py, grupos.py, exportar_web.py)
docs/             Documentación (exploracion.md, limpieza.md, referencia.md, modelo.md, modelo_inventario.md, modelo_lineal.md, grupos.md)
web/              Aplicación web por pestañas (Vite + React + Recharts)
requirements.txt  Dependencias con versiones fijas
```

## Avance
- [x] 1. Exploración
- [x] 2. Limpieza ([docs/limpieza.md](docs/limpieza.md))
- [x] 3. Modelo ([docs/referencia.md](docs/referencia.md), [docs/modelo.md](docs/modelo.md), [docs/modelo_inventario.md](docs/modelo_inventario.md), [docs/modelo_lineal.md](docs/modelo_lineal.md))
- [x] 4. Web

## Hallazgos
- El archivo contiene dos hojas (`Year 2009-2010` con 525,461 filas y `Year 2010-2011` con 541,910 filas), sumando 1,067,371 registros y 8 columnas entre el 2009-12-01 y el 2011-12-09.
- Ambas hojas se solapan durante 8 días calendario (2010-12-01 a 2010-12-09, con 22,523 filas en cada hoja), lo que eleva las filas duplicadas exactas a 34,335 (3.22%) al combinar el conjunto completo.
- Solo `Customer ID` (243,007 nulos, 22.77%) y `Description` (4,382 nulos, 0.41%) presentan valores faltantes.
- Existen 22,950 filas con `Quantity <= 0` (2.15%, todas negativas) y 6,207 filas con `Price <= 0` (0.58%, de las cuales 5 son negativas y 6,202 iguales a cero).
- Se detectaron 62 códigos de `StockCode` que no corresponden a productos estándar (6,093 filas, 0.57%), como `POST`, `DOT`, `M`, `C2`, `D`, `BANK CHARGES`, `ADJUST` y `AMAZONFEE`.
