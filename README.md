# Anticipando la demanda semanal

[Ver demo](https://enzogulppiparedes.github.io/prediccion-demanda/)

![Captura de la aplicación](docs/captura.png)

## Objetivo
Se evalúa si es posible anticipar la demanda semanal de los 100 productos principales de una tienda online británica comparando tres modelos con un promedio móvil de cuatro semanas, y se publican los resultados en una página web.

## Datos
- Fuente: [Online Retail II (UCI)](https://archive.ics.uci.edu/dataset/502/online+retail+ii), de Daqing Chen.
- Licencia: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- El archivo no se incluye en el repositorio. Se descarga desde la fuente, se descomprime y se deja `online_retail_II.xlsx` en `data/raw/`.

## Resultados
Resultados en el periodo de prueba (13 semanas, del `2011-09-05` al `2011-11-28`, sobre 100 productos), tomados de [docs/modelo_lineal.md](docs/modelo_lineal.md):

| Método | Error (WAPE) | Corto o largo |
| --- | ---: | ---: |
| Referencia (promedio 4 semanas) | 53.00% | 7.33% corto |
| LightGBM (`regression_l1`) | 49.48% | 26.55% corto |
| LightGBM Tweedie | 51.81% | 17.36% corto |
| Regresión lineal (Ridge) | 50.64% | 9.32% corto |

## Conclusiones
- No hay un ganador claro. LightGBM falla menos, pero se queda corto.
- La regresión lineal, mucho más simple, anda casi igual.
- Los productos con picos son los más difíciles para todos.
- La regresión y Tweedie se probaron cuando ya se conocían los resultados de prueba.

## Cómo ejecutar
Antes de ejecutar, se coloca `online_retail_II.xlsx` en `data/raw/`.

En Windows (PowerShell), se crea el entorno virtual, se instalan las dependencias de `requirements.txt` y se ejecutan los scripts en orden:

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

Para levantar la web en desarrollo o compilar la versión estática:

```powershell
cd web
npm install
npm run dev
npm run build
```

## Estructura
```
data/raw/         Datos originales (no se suben)
data/processed/   Datos limpios, panel semanal y predicciones (no se suben)
src/              Scripts de exploración, limpieza, modelos, grupos y exportación
docs/             Reportes generados por los scripts y captura de la web
web/              Aplicación web (Vite + React + Recharts)
requirements.txt  Dependencias de Python con versiones fijas
```

## Avance
- [x] 1. Exploración ([docs/exploracion.md](docs/exploracion.md))
- [x] 2. Limpieza ([docs/limpieza.md](docs/limpieza.md))
- [x] 3. Modelo y grupos ([docs/referencia.md](docs/referencia.md), [docs/modelo.md](docs/modelo.md), [docs/modelo_inventario.md](docs/modelo_inventario.md), [docs/modelo_lineal.md](docs/modelo_lineal.md), [docs/grupos.md](docs/grupos.md))
- [x] 4. Web (`web/`, publicada en GitHub Pages)

## Hallazgos
- El archivo original reúne 1,067,371 filas en dos hojas entre el `2009-12-01` y el `2011-12-09`, con 22,523 filas solapadas idénticas entre ambas hojas.
- Tras eliminar solapamiento, precios no positivos, códigos administrativos, anulaciones emparejadas y cantidades no positivas, se conservan 1,009,037 filas limpias (94.53%).
- Se construye un panel de 104 semanas completas para los 100 productos de mayores ingresos con ventas en al menos 90% de las semanas de entrenamiento.
- Al agrupar esos productos con K-Means sobre entrenamiento se obtienen tres grupos: Estables (60), Suben a fin de año (24) y Con picos (16).
