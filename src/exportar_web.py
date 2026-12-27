import json
from pathlib import Path

import duckdb


ROOT = Path(__file__).resolve().parent.parent
VENTAS_PARQUET = ROOT / "data" / "processed" / "ventas_limpias.parquet"
SEMANAL_PARQUET = ROOT / "data" / "processed" / "semanal.parquet"
PREDS_LGB_PARQUET = ROOT / "data" / "processed" / "predicciones.parquet"
PREDS_TW_PARQUET = ROOT / "data" / "processed" / "predicciones_inventario.parquet"
PREDS_LIN_PARQUET = ROOT / "data" / "processed" / "predicciones_lineal.parquet"
GRUPOS_PARQUET = ROOT / "data" / "processed" / "grupos.parquet"
OUTPUT_JSON = ROOT / "web" / "public" / "datos" / "datos.json"

GROUP_ORDER = [
    ("Estables", "Se venden parejo casi todo el año."),
    ("Suben a fin de año", "Se venden más entre septiembre y noviembre."),
    ("Con picos", "De repente llega un pedido muy grande."),
]

METHOD_SPECS = [
    ("lightgbm", "LightGBM", "LightGBM (L1)"),
    ("lineal", "Regresión lineal", "Regresión lineal (Ridge)"),
    ("tweedie", "LightGBM Tweedie", "LightGBM Tweedie"),
]


def safe_ratio(num: float, den: float) -> float | None:
    if den == 0:
        return None
    return round(float(num) / float(den), 6)


def main() -> None:
    ventas_sql = VENTAS_PARQUET.as_posix().replace("'", "''")
    semanal_sql = SEMANAL_PARQUET.as_posix().replace("'", "''")
    lgb_sql = PREDS_LGB_PARQUET.as_posix().replace("'", "''")
    tw_sql = PREDS_TW_PARQUET.as_posix().replace("'", "''")
    lin_sql = PREDS_LIN_PARQUET.as_posix().replace("'", "''")
    grp_sql = GRUPOS_PARQUET.as_posix().replace("'", "''")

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

        # 2. Vista unificada de predicciones (validación + prueba)
        con.execute(
            f"""
            CREATE TEMP VIEW all_preds AS
            SELECT
                b.semana,
                b.stock_code,
                b.periodo,
                CAST(b.real AS DOUBLE) AS real,
                CAST(b.referencia AS DOUBLE) AS referencia,
                CAST(b.prediccion AS DOUBLE) AS lightgbm,
                CAST(l.prediccion AS DOUBLE) AS lineal,
                CAST(t.prediccion AS DOUBLE) AS tweedie
            FROM read_parquet('{lgb_sql}') b
            INNER JOIN read_parquet('{lin_sql}') l
                ON b.semana = l.semana AND b.stock_code = l.stock_code
            INNER JOIN read_parquet('{tw_sql}') t
                ON b.semana = t.semana AND b.stock_code = t.stock_code
            """
        )

        # 3. Métricas globales en prueba (referencia + 3 modelos)
        test_totals = con.execute(
            """
            SELECT
                SUM(real) AS sum_real,
                SUM(ABS(real - referencia)) AS abs_ref,
                SUM(referencia - real) AS err_ref,
                AVG(ABS(real - referencia)) AS mae_ref,
                SUM(ABS(real - lightgbm)) AS abs_lgb,
                SUM(lightgbm - real) AS err_lgb,
                AVG(ABS(real - lightgbm)) AS mae_lgb,
                SUM(ABS(real - lineal)) AS abs_lin,
                SUM(lineal - real) AS err_lin,
                AVG(ABS(real - lineal)) AS mae_lin,
                SUM(ABS(real - tweedie)) AS abs_tw,
                SUM(tweedie - real) AS err_tw,
                AVG(ABS(real - tweedie)) AS mae_tw
            FROM all_preds
            WHERE periodo = 'prueba'
            """
        ).fetchone()

        (
            sum_real,
            abs_ref, err_ref, mae_ref,
            abs_lgb, err_lgb, mae_lgb,
            abs_lin, err_lin, mae_lin,
            abs_tw, err_tw, mae_tw,
        ) = test_totals

        # Semanas en prueba: total predicho < vendido y ganadas en WAPE a la referencia
        weekly_test_rows = con.execute(
            """
            SELECT
                semana::VARCHAR AS semana,
                SUM(real) AS real_tot,
                SUM(referencia) AS ref_tot,
                SUM(lightgbm) AS lgb_tot,
                SUM(lineal) AS lin_tot,
                SUM(tweedie) AS tw_tot,
                SUM(ABS(real - referencia)) AS abs_ref,
                SUM(ABS(real - lightgbm)) AS abs_lgb,
                SUM(ABS(real - lineal)) AS abs_lin,
                SUM(ABS(real - tweedie)) AS abs_tw
            FROM all_preds
            WHERE periodo = 'prueba'
            GROUP BY 1
            ORDER BY 1
            """
        ).fetchall()

        n_test_weeks = len(weekly_test_rows)
        ref_under_weeks = sum(1 for r in weekly_test_rows if r[2] < r[1])
        weekly_counts = {
            "lightgbm": {
                "semanas_menor_vendido": sum(1 for r in weekly_test_rows if r[3] < r[1]),
                "semanas_ganadas_ref": sum(1 for r in weekly_test_rows if r[7] < r[6]),
            },
            "lineal": {
                "semanas_menor_vendido": sum(1 for r in weekly_test_rows if r[4] < r[1]),
                "semanas_ganadas_ref": sum(1 for r in weekly_test_rows if r[8] < r[6]),
            },
            "tweedie": {
                "semanas_menor_vendido": sum(1 for r in weekly_test_rows if r[5] < r[1]),
                "semanas_ganadas_ref": sum(1 for r in weekly_test_rows if r[9] < r[6]),
            },
        }

        # 4. Descripción más frecuente por StockCode desde ventas_limpias.parquet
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

        # 5. Métricas en prueba por producto
        prod_test_rows = con.execute(
            """
            SELECT
                stock_code,
                SUM(real) AS sr,
                SUM(ABS(real - referencia)) AS ar,
                SUM(referencia - real) AS er,
                SUM(ABS(real - lightgbm)) AS al,
                SUM(lightgbm - real) AS el,
                SUM(ABS(real - lineal)) AS ai,
                SUM(lineal - real) AS ei,
                SUM(ABS(real - tweedie)) AS at,
                SUM(tweedie - real) AS et
            FROM all_preds
            WHERE periodo = 'prueba'
            GROUP BY 1
            ORDER BY sr DESC, stock_code ASC
            """
        ).fetchall()

        prod_metrics_map: dict[str, dict] = {}
        ordered_codes: list[str] = []
        prod_wins = {"lightgbm": 0, "lineal": 0, "tweedie": 0}

        for code, sr, ar, er, al, el, ai, ei, at, et in prod_test_rows:
            ordered_codes.append(code)
            w_ref = safe_ratio(ar, sr)
            w_lgb = safe_ratio(al, sr)
            w_lin = safe_ratio(ai, sr)
            w_tw = safe_ratio(at, sr)

            if w_ref is not None:
                if w_lgb is not None and w_lgb < w_ref:
                    prod_wins["lightgbm"] += 1
                if w_lin is not None and w_lin < w_ref:
                    prod_wins["lineal"] += 1
                if w_tw is not None and w_tw < w_ref:
                    prod_wins["tweedie"] += 1

            prod_metrics_map[code] = {
                "unidades_reales": int(round(sr)),
                "referencia": {"wape": w_ref, "sesgo": safe_ratio(er, sr)},
                "lightgbm": {"wape": w_lgb, "sesgo": safe_ratio(el, sr)},
                "lineal": {"wape": w_lin, "sesgo": safe_ratio(ei, sr)},
                "tweedie": {"wape": w_tw, "sesgo": safe_ratio(et, sr)},
            }

        # 6. Grupos: cantidad, 3 ejemplos con más unidades en prueba y WAPE en prueba
        group_metrics_rows = con.execute(
            f"""
            SELECT
                g.grupo,
                COUNT(DISTINCT p.stock_code) AS cantidad,
                SUM(p.real) AS sr,
                SUM(ABS(p.real - p.referencia)) AS ar,
                SUM(ABS(p.real - p.lightgbm)) AS al,
                SUM(ABS(p.real - p.lineal)) AS ai,
                SUM(ABS(p.real - p.tweedie)) AS at
            FROM all_preds p
            INNER JOIN read_parquet('{grp_sql}') g ON p.stock_code = g.stock_code
            WHERE p.periodo = 'prueba'
            GROUP BY 1
            """
        ).fetchall()

        group_examples_rows = con.execute(
            f"""
            WITH prod_test AS (
                SELECT
                    g.grupo,
                    p.stock_code,
                    SUM(p.real) AS unidades_prueba,
                    ROW_NUMBER() OVER (
                        PARTITION BY g.grupo
                        ORDER BY SUM(p.real) DESC, p.stock_code ASC
                    ) AS rn
                FROM all_preds p
                INNER JOIN read_parquet('{grp_sql}') g ON p.stock_code = g.stock_code
                WHERE p.periodo = 'prueba'
                GROUP BY 1, 2
            )
            SELECT grupo, stock_code
            FROM prod_test
            WHERE rn <= 3
            ORDER BY grupo, rn
            """
        ).fetchall()

        # 7. Serie semanal completa + predicciones por producto
        series_rows = con.execute(
            f"""
            SELECT
                s.stock_code,
                s.semana::VARCHAR AS semana,
                s.periodo,
                CAST(s.unidades AS BIGINT) AS real,
                p.referencia,
                p.lightgbm,
                p.lineal,
                p.tweedie
            FROM read_parquet('{semanal_sql}') s
            LEFT JOIN all_preds p
                ON s.semana = p.semana
               AND s.stock_code = p.stock_code
            ORDER BY s.stock_code, s.semana
            """
        ).fetchall()
    finally:
        con.close()

    series_map: dict[str, list[dict]] = {code: [] for code in ordered_codes}
    for code, semana, periodo, real, ref_v, lgb_v, lin_v, tw_v in series_rows:
        series_map[code].append(
            {
                "semana": semana,
                "periodo": periodo,
                "real": int(real),
                "referencia": None if ref_v is None else round(float(ref_v), 2),
                "lightgbm": None if lgb_v is None else round(float(lgb_v), 2),
                "lineal": None if lin_v is None else round(float(lin_v), 2),
                "tweedie": None if tw_v is None else round(float(tw_v), 2),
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

    method_agg = {
        "lightgbm": (abs_lgb, err_lgb, mae_lgb),
        "lineal": (abs_lin, err_lin, mae_lin),
        "tweedie": (abs_tw, err_tw, mae_tw),
    }

    metodos = {}
    for key, nombre, nombre_largo in METHOD_SPECS:
        abs_m, err_m, mae_m = method_agg[key]
        metodos[key] = {
            "id": key,
            "nombre": nombre,
            "nombre_largo": nombre_largo,
            "wape": safe_ratio(abs_m, sum_real),
            "sesgo": safe_ratio(err_m, sum_real),
            "mae": round(float(mae_m), 2),
            "semanas_menor_vendido": weekly_counts[key]["semanas_menor_vendido"],
            "semanas_ganadas_ref": weekly_counts[key]["semanas_ganadas_ref"],
            "productos_ganados_ref": prod_wins[key],
        }

    group_examples_map: dict[str, list[str]] = {}
    for grupo, code in group_examples_rows:
        group_examples_map.setdefault(grupo, []).append(desc_map.get(code, code))

    group_metrics_map: dict[str, dict] = {}
    for grupo, cantidad, sr, ar, al, ai, at in group_metrics_rows:
        group_metrics_map[grupo] = {
            "cantidad": int(cantidad),
            "wape_prueba": {
                "referencia": safe_ratio(ar, sr),
                "lightgbm": safe_ratio(al, sr),
                "lineal": safe_ratio(ai, sr),
                "tweedie": safe_ratio(at, sr),
            },
        }

    grupos = [
        {
            "nombre": nombre,
            "descripcion": descripcion,
            "cantidad": group_metrics_map[nombre]["cantidad"],
            "ejemplos": group_examples_map.get(nombre, []),
            "wape_prueba": group_metrics_map[nombre]["wape_prueba"],
        }
        for nombre, descripcion in GROUP_ORDER
        if nombre in group_metrics_map
    ]

    payload = {
        "resumen": {
            "n_productos": len(productos),
            "semanas_prueba": n_test_weeks,
            "periodos": periodos,
            "referencia": {
                "nombre": "Referencia (promedio 4 semanas)",
                "wape": safe_ratio(abs_ref, sum_real),
                "sesgo": safe_ratio(err_ref, sum_real),
                "mae": round(float(mae_ref), 2),
                "semanas_menor_vendido": ref_under_weeks,
            },
            "metodos": metodos,
        },
        "grupos": grupos,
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
