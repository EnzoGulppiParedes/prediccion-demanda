from pathlib import Path

import duckdb
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
DEMANDA_PARQUET = ROOT / "data" / "processed" / "demanda_diaria.parquet"
SEMANAL_PARQUET = ROOT / "data" / "processed" / "semanal.parquet"
REPORT_PATH = ROOT / "docs" / "referencia.md"

INCOMPLETE_WEEKS = ("2009-11-30", "2011-12-05")

TRAIN_START = "2009-12-07"
TRAIN_END = "2011-05-30"
VAL_START = "2011-06-06"
VAL_END = "2011-08-29"
TEST_START = "2011-09-05"
TEST_END = "2011-11-28"

MIN_WEEKS_RATIO = 0.90
TOP_N_PRODUCTS = 100


def fmt_int(n: int) -> str:
    return f"{int(n):,}"


def fmt_float(x: float) -> str:
    return f"{float(x):,.2f}"


def fmt_pct(x: float, signed: bool = False) -> str:
    val = float(x) * 100.0
    if signed:
        return f"{val:+.2f}%"
    return f"{val:.2f}%"


def build_weekly_dataset() -> tuple[pd.DataFrame, dict]:
    """Agrupa demanda_diaria.parquet por semana (lunes a domingo) con DuckDB,
    filtra productos usando solo entrenamiento, completa con 0 las semanas sin ventas
    y guarda data/processed/semanal.parquet."""
    SEMANAL_PARQUET.parent.mkdir(parents=True, exist_ok=True)
    demanda_sql = DEMANDA_PARQUET.as_posix().replace("'", "''")
    semanal_sql = SEMANAL_PARQUET.as_posix().replace("'", "''")

    con = duckdb.connect()
    try:
        # 1-2. Agrupar por semana (lunes a domingo) y descartar semanas incompletas
        con.execute(
            f"""
            CREATE TEMP VIEW semanal_raw AS
            SELECT
                CAST(DATE_TRUNC('week', fecha) AS DATE) AS semana,
                stock_code,
                CAST(SUM(unidades) AS BIGINT) AS unidades,
                ROUND(SUM(ingresos), 2) AS ingresos
            FROM read_parquet('{demanda_sql}')
            WHERE CAST(DATE_TRUNC('week', fecha) AS DATE) NOT IN (
                DATE '{INCOMPLETE_WEEKS[0]}',
                DATE '{INCOMPLETE_WEEKS[1]}'
            )
            GROUP BY 1, 2
            """
        )

        # 3. Calendario completo de semanas (lunes) y asignación de periodo
        con.execute(
            f"""
            CREATE TEMP VIEW calendario AS
            SELECT
                CAST(gs AS DATE) AS semana,
                CASE
                    WHEN CAST(gs AS DATE) BETWEEN DATE '{TRAIN_START}' AND DATE '{TRAIN_END}'
                        THEN 'entrenamiento'
                    WHEN CAST(gs AS DATE) BETWEEN DATE '{VAL_START}' AND DATE '{VAL_END}'
                        THEN 'validación'
                    WHEN CAST(gs AS DATE) BETWEEN DATE '{TEST_START}' AND DATE '{TEST_END}'
                        THEN 'prueba'
                END AS periodo
            FROM generate_series(DATE '{TRAIN_START}', DATE '{TEST_END}', INTERVAL 7 DAY) t(gs)
            """
        )

        # 4. Selección de productos usando SOLO entrenamiento:
        #    al menos 90% de las semanas de entrenamiento con ventas y top 100 por ingresos
        con.execute(
            f"""
            CREATE TEMP VIEW productos_elegibles AS
            WITH total_train AS (
                SELECT COUNT(*) AS n_semanas
                FROM calendario
                WHERE periodo = 'entrenamiento'
            ),
            train_stats AS (
                SELECT
                    s.stock_code,
                    COUNT(DISTINCT s.semana) AS semanas_con_venta,
                    SUM(s.ingresos) AS ingresos_entrenamiento
                FROM semanal_raw s
                INNER JOIN calendario c ON s.semana = c.semana
                WHERE c.periodo = 'entrenamiento'
                  AND s.unidades > 0
                GROUP BY 1
            )
            SELECT
                ts.stock_code,
                ts.semanas_con_venta,
                ts.ingresos_entrenamiento
            FROM train_stats ts
            CROSS JOIN total_train tt
            WHERE ts.semanas_con_venta >= {MIN_WEEKS_RATIO} * tt.n_semanas
            """
        )

        con.execute(
            f"""
            CREATE TEMP VIEW productos_seleccionados AS
            SELECT stock_code
            FROM productos_elegibles
            ORDER BY ingresos_entrenamiento DESC, stock_code ASC
            LIMIT {TOP_N_PRODUCTS}
            """
        )

        # 5. Completar con 0 las semanas sin ventas y guardar data/processed/semanal.parquet
        con.execute(
            f"""
            COPY (
                SELECT
                    c.semana,
                    p.stock_code,
                    CAST(COALESCE(s.unidades, 0) AS BIGINT) AS unidades,
                    c.periodo
                FROM calendario c
                CROSS JOIN productos_seleccionados p
                LEFT JOIN semanal_raw s
                    ON c.semana = s.semana
                   AND p.stock_code = s.stock_code
                ORDER BY p.stock_code, c.semana
            )
            TO '{semanal_sql}' (FORMAT PARQUET)
            """
        )

        # Estadísticas de metadatos y lectura del panel semanal
        period_counts = con.execute(
            """
            SELECT periodo, MIN(semana) AS inicio, MAX(semana) AS fin, COUNT(*) AS semanas
            FROM calendario
            GROUP BY 1
            ORDER BY inicio
            """
        ).df()

        eligible_count = int(
            con.execute("SELECT COUNT(*) FROM productos_elegibles").fetchone()[0]
        )
        selected_count = int(
            con.execute("SELECT COUNT(*) FROM productos_seleccionados").fetchone()[0]
        )
        total_rows = int(
            con.execute(f"SELECT COUNT(*) FROM read_parquet('{semanal_sql}')").fetchone()[0]
        )
        zero_rows = int(
            con.execute(
                f"SELECT COUNT(*) FROM read_parquet('{semanal_sql}') WHERE unidades = 0"
            ).fetchone()[0]
        )

        # 6. Calcular predicciones a 1 semana vista usando solo datos anteriores
        preds_df = con.execute(
            f"""
            WITH base AS (
                SELECT
                    semana,
                    stock_code,
                    CAST(unidades AS DOUBLE) AS real,
                    periodo,
                    LAG(CAST(unidades AS DOUBLE), 1) OVER (
                        PARTITION BY stock_code ORDER BY semana
                    ) AS pred_sem_ant,
                    AVG(CAST(unidades AS DOUBLE)) OVER (
                        PARTITION BY stock_code ORDER BY semana
                        ROWS BETWEEN 4 PRECEDING AND 1 PRECEDING
                    ) AS pred_prom_4sem,
                    LAG(CAST(unidades AS DOUBLE), 52) OVER (
                        PARTITION BY stock_code ORDER BY semana
                    ) AS pred_anio_ant
                FROM read_parquet('{semanal_sql}')
            )
            SELECT *
            FROM base
            WHERE periodo IN ('validación', 'prueba')
            ORDER BY stock_code, semana
            """
        ).df()
    finally:
        con.close()

    meta = {
        "period_counts": period_counts,
        "eligible_count": eligible_count,
        "selected_count": selected_count,
        "total_rows": total_rows,
        "zero_rows": zero_rows,
    }
    return preds_df, meta


def compute_metrics(df: pd.DataFrame, pred_col: str) -> dict:
    real = df["real"]
    pred = df[pred_col]
    if pred.isna().any():
        raise ValueError(f"Se encontraron predicciones nulas en {pred_col}.")
    abs_err = (real - pred).abs()
    sum_real = float(real.sum())
    wape = float(abs_err.sum()) / sum_real
    mae = float(abs_err.mean())
    sesgo = float((pred - real).sum()) / sum_real
    return {
        "wape": wape,
        "mae": mae,
        "sesgo": sesgo,
        "obs": len(df),
        "suma_real": sum_real,
    }


def write_report(meta: dict, results: list[dict], best_method: dict) -> None:
    lines: list[str] = []
    lines.append("# Predicciones de referencia (semanal)")
    lines.append("")
    lines.append(
        "Evaluación de métodos de referencia a 1 semana vista, generada automáticamente por "
        "`src/referencia.py` a partir de `data/processed/demanda_diaria.parquet`."
    )
    lines.append("")

    # 1. Periodos y cobertura
    lines.append("## 1. Periodos y conjunto semanal")
    lines.append("")
    lines.append(
        f"- Semanas descartadas por estar incompletas: `{INCOMPLETE_WEEKS[0]}` y `{INCOMPLETE_WEEKS[1]}`."
    )
    lines.append(
        f"- Criterio de selección de productos (usando solo entrenamiento): ventas en al menos "
        f"**{int(MIN_WEEKS_RATIO * 100)}%** de las semanas (**{fmt_int(meta['eligible_count'])}** "
        f"productos elegibles), tomando los **{fmt_int(meta['selected_count'])}** con mayores ingresos."
    )
    lines.append(
        f"- Panel completo guardado en `data/processed/semanal.parquet`: "
        f"**{fmt_int(meta['total_rows'])}** filas (`semana`, `stock_code`, `unidades`, `periodo`), "
        f"con **{fmt_int(meta['zero_rows'])}** semanas sin ventas completadas con `0`."
    )
    lines.append("")

    lines.append("| Periodo | Primera semana (lunes) | Última semana (lunes) | Semanas | Filas (producto-semana) |")
    lines.append("| --- | --- | --- | ---: | ---: |")
    total_weeks = 0
    for _, row in meta["period_counts"].iterrows():
        n_weeks = int(row["semanas"])
        total_weeks += n_weeks
        n_rows = n_weeks * meta["selected_count"]
        inicio = str(row["inicio"])[:10]
        fin = str(row["fin"])[:10]
        lines.append(
            f"| {row['periodo']} | {inicio} | {fin} | {fmt_int(n_weeks)} | {fmt_int(n_rows)} |"
        )
    lines.append(
        f"| **Total** | **{TRAIN_START}** | **{TEST_END}** | **{fmt_int(total_weeks)}** | "
        f"**{fmt_int(meta['total_rows'])}** |"
    )
    lines.append("")

    # 2. Resultados por método
    lines.append("## 2. Métricas por método de referencia")
    lines.append("")
    lines.append("Predicciones a 1 semana vista utilizando únicamente datos anteriores a cada semana:")
    lines.append("")
    lines.append("- **WAPE** = $\\sum |\\text{real} - \\text{pred}| / \\sum \\text{real}$")
    lines.append("- **MAE** = promedio de $|\\text{real} - \\text{pred}|$ (unidades por producto-semana)")
    lines.append("- **Sesgo** = $\\sum (\\text{pred} - \\text{real}) / \\sum \\text{real}$")
    lines.append("")

    lines.append(
        "| Método | WAPE (validación) | MAE (validación) | Sesgo (validación) | "
        "WAPE (prueba) | MAE (prueba) | Sesgo (prueba) |"
    )
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for item in results:
        v = item["validación"]
        t = item["prueba"]
        name = f"**{item['nombre']}**" if item["nombre"] == best_method["nombre"] else item["nombre"]
        lines.append(
            f"| {name} | {fmt_pct(v['wape'])} | {fmt_float(v['mae'])} | {fmt_pct(v['sesgo'], signed=True)} | "
            f"{fmt_pct(t['wape'])} | {fmt_float(t['mae'])} | {fmt_pct(t['sesgo'], signed=True)} |"
        )
    lines.append("")

    # 3. Mejor método en validación
    lines.append("## 3. Referencia ganadora en validación")
    lines.append("")
    lines.append(
        f"El método con menor WAPE en validación es **{best_method['nombre']}**, con un WAPE de "
        f"**{fmt_pct(best_method['validación']['wape'])}** (MAE = **{fmt_float(best_method['validación']['mae'])}**, "
        f"sesgo = **{fmt_pct(best_method['validación']['sesgo'], signed=True)}**). "
        f"En prueba obtiene un WAPE de **{fmt_pct(best_method['prueba']['wape'])}** "
        f"(MAE = **{fmt_float(best_method['prueba']['mae'])}**, "
        f"sesgo = **{fmt_pct(best_method['prueba']['sesgo'], signed=True)}**)."
    )
    lines.append("")

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    preds_df, meta = build_weekly_dataset()

    methods = [
        ("Semana anterior", "pred_sem_ant"),
        ("Promedio de las 4 semanas anteriores", "pred_prom_4sem"),
        ("Misma semana del año anterior (52 semanas antes)", "pred_anio_ant"),
    ]

    val_df = preds_df.loc[preds_df["periodo"] == "validación"]
    test_df = preds_df.loc[preds_df["periodo"] == "prueba"]

    results: list[dict] = []
    for name, col in methods:
        results.append(
            {
                "nombre": name,
                "validación": compute_metrics(val_df, col),
                "prueba": compute_metrics(test_df, col),
            }
        )

    best_method = min(results, key=lambda r: r["validación"]["wape"])

    write_report(meta=meta, results=results, best_method=best_method)

    print(f"Panel semanal guardado en: {SEMANAL_PARQUET}")
    print(f"Reporte generado en: {REPORT_PATH}")


if __name__ == "__main__":
    main()
