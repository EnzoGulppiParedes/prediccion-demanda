import json
from pathlib import Path

import duckdb


ROOT = Path(__file__).resolve().parent.parent
VENTAS_PARQUET = ROOT / "data" / "processed" / "ventas_limpias.parquet"
SEMANAL_PARQUET = ROOT / "data" / "processed" / "semanal.parquet"
PREDICCIONES_PARQUET = ROOT / "data" / "processed" / "predicciones.parquet"
OUTPUT_JSON = ROOT / "web" / "public" / "datos" / "datos.json"


def safe_ratio(num: float, den: float) -> float | None:
    if den == 0:
        return None
    return round(float(num) / float(den), 6)


def main() -> None:
    ventas_sql = VENTAS_PARQUET.as_posix().replace("'", "''")
    semanal_sql = SEMANAL_PARQUET.as_posix().replace("'", "''")
    preds_sql = PREDICCIONES_PARQUET.as_posix().replace("'", "''")

    con = duckdb.connect()
    try:
        # 1. Periodos desde semanal.parquet
        periodos_rows = con.execute(
            f"""
            SELECT
                periodo,
                MIN(semana)::VARCHAR AS inicio,
                MAX(semana)::VARCHAR AS fin,
                COUNT(DISTINCT semana) AS semanas
            FROM read_parquet('{semanal_sql}')
            GROUP BY 1
            ORDER BY inicio
            """
        ).fetchall()

        periodos: dict[str, dict] = {}
        for periodo, inicio, fin, semanas in periodos_rows:
            periodos[periodo] = {
                "inicio": inicio,
                "fin": fin,
                "semanas": int(semanas),
            }

        # 2. Métricas globales en prueba (modelo vs referencia)
        global_test = con.execute(
            f"""
            SELECT
                SUM(real) AS sum_real,
                SUM(ABS(real - prediccion)) AS sum_abs_mod,
                SUM(ABS(real - referencia)) AS sum_abs_ref,
                SUM(prediccion - real) AS sum_err_mod,
                SUM(referencia - real) AS sum_err_ref,
                AVG(ABS(real - prediccion)) AS mae_mod,
                AVG(ABS(real - referencia)) AS mae_ref
            FROM read_parquet('{preds_sql}')
            WHERE periodo = 'prueba'
            """
        ).fetchone()

        sum_real, sum_abs_mod, sum_abs_ref, sum_err_mod, sum_err_ref, mae_mod, mae_ref = (
            global_test
        )

        # 3. Descripción más frecuente por StockCode desde ventas_limpias.parquet
        desc_rows = con.execute(
            f"""
            WITH selected AS (
                SELECT DISTINCT stock_code
                FROM read_parquet('{semanal_sql}')
            ),
            counts AS (
                SELECT
                    v.StockCode AS stock_code,
                    TRIM(v.Description) AS descripcion,
                    COUNT(*) AS n
                FROM read_parquet('{ventas_sql}') v
                INNER JOIN selected s ON v.StockCode = s.stock_code
                WHERE v.Description IS NOT NULL AND TRIM(v.Description) != ''
                GROUP BY 1, 2
            ),
            ranked AS (
                SELECT
                    stock_code,
                    descripcion,
                    ROW_NUMBER() OVER (
                        PARTITION BY stock_code
                        ORDER BY n DESC, descripcion ASC
                    ) AS rn
                FROM counts
            )
            SELECT stock_code, descripcion
            FROM ranked
            WHERE rn = 1
            """
        ).fetchall()
        desc_map = {code: desc for code, desc in desc_rows}

        # 4. Métricas en prueba por producto
        prod_test_rows = con.execute(
            f"""
            SELECT
                stock_code,
                SUM(real) AS sum_real,
                SUM(ABS(real - prediccion)) AS sum_abs_mod,
                SUM(ABS(real - referencia)) AS sum_abs_ref,
                SUM(prediccion - real) AS sum_err_mod,
                SUM(referencia - real) AS sum_err_ref
            FROM read_parquet('{preds_sql}')
            WHERE periodo = 'prueba'
            GROUP BY 1
            ORDER BY sum_real DESC, stock_code ASC
            """
        ).fetchall()

        prod_metrics_map: dict[str, dict] = {}
        ordered_codes: list[str] = []
        for code, sr, sam, sar, sem, ser in prod_test_rows:
            ordered_codes.append(code)
            prod_metrics_map[code] = {
                "wape_modelo": safe_ratio(sam, sr),
                "wape_referencia": safe_ratio(sar, sr),
                "sesgo_modelo": safe_ratio(sem, sr),
                "sesgo_referencia": safe_ratio(ser, sr),
                "unidades_reales": int(round(sr)),
            }

        # 5. Serie semanal completa + predicción y referencia por producto
        series_rows = con.execute(
            f"""
            SELECT
                s.stock_code,
                s.semana::VARCHAR AS semana,
                s.periodo,
                CAST(s.unidades AS BIGINT) AS real,
                p.prediccion AS modelo,
                p.referencia AS referencia
            FROM read_parquet('{semanal_sql}') s
            LEFT JOIN read_parquet('{preds_sql}') p
                ON s.semana = p.semana
               AND s.stock_code = p.stock_code
            ORDER BY s.stock_code, s.semana
            """
        ).fetchall()
    finally:
        con.close()

    series_map: dict[str, list[dict]] = {code: [] for code in ordered_codes}
    for code, semana, periodo, real, modelo, referencia in series_rows:
        series_map[code].append(
            {
                "semana": semana,
                "periodo": periodo,
                "real": int(real),
                "modelo": None if modelo is None else round(float(modelo), 2),
                "referencia": None if referencia is None else round(float(referencia), 2),
            }
        )

    productos = [
        {
            "stock_code": code,
            "descripcion": desc_map.get(code, "(sin descripción)"),
            "metricas_prueba": prod_metrics_map[code],
            "serie": series_map[code],
        }
        for code in ordered_codes
    ]

    payload = {
        "resumen": {
            "n_productos": len(productos),
            "periodos": periodos,
            "prueba": {
                "wape_modelo": safe_ratio(sum_abs_mod, sum_real),
                "wape_referencia": safe_ratio(sum_abs_ref, sum_real),
                "sesgo_modelo": safe_ratio(sum_err_mod, sum_real),
                "sesgo_referencia": safe_ratio(sum_err_ref, sum_real),
                "mae_modelo": round(float(mae_mod), 2),
                "mae_referencia": round(float(mae_ref), 2),
            },
        },
        "productos": productos,
    }

    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    size_kb = OUTPUT_JSON.stat().st_size / 1024.0
    print(f"JSON exportado en: {OUTPUT_JSON} ({size_kb:.1f} KB, {len(productos)} productos)")


if __name__ == "__main__":
    main()
