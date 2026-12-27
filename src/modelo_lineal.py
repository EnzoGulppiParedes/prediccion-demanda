from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


ROOT = Path(__file__).resolve().parent.parent
SEMANAL_PARQUET = ROOT / "data" / "processed" / "semanal.parquet"
PREDS_BASE_PARQUET = ROOT / "data" / "processed" / "predicciones.parquet"
PREDS_INV_PARQUET = ROOT / "data" / "processed" / "predicciones_inventario.parquet"
PREDS_LIN_PARQUET = ROOT / "data" / "processed" / "predicciones_lineal.parquet"
REPORT_PATH = ROOT / "docs" / "modelo_lineal.md"

ALPHA_GRID = [0.1, 1, 10, 100, 1000]
SEED = 42

NUMERIC_COLS = [
    "ventas_lag_1",
    "ventas_lag_2",
    "ventas_lag_3",
    "ventas_lag_4",
    "ventas_lag_52",
    "promedio_4",
    "promedio_8",
    "promedio_13",
    "desviacion_4",
]
CATEGORICAL_COLS = ["stock_code", "semana_anio", "mes"]
FEATURE_COLS = NUMERIC_COLS + CATEGORICAL_COLS


def fmt_int(n: int) -> str:
    return f"{int(n):,}"


def fmt_float(x: float) -> str:
    return f"{float(x):,.2f}"


def fmt_pct(x: float, signed: bool = False) -> str:
    val = float(x) * 100.0
    if signed:
        return f"{val:+.2f}%"
    return f"{val:.2f}%"


def compute_metrics(real: pd.Series, pred: pd.Series) -> dict:
    abs_err = (real - pred).abs()
    sum_real = float(real.sum())
    wape = float(abs_err.sum()) / sum_real
    mae = float(abs_err.mean())
    sesgo = float((pred - real).sum()) / sum_real
    return {
        "wape": wape,
        "mae": mae,
        "sesgo": sesgo,
        "obs": len(real),
        "suma_real": sum_real,
    }


def count_under_weeks(df: pd.DataFrame, real_col: str, pred_col: str) -> tuple[int, int]:
    weekly = df.groupby("semana", sort=True)[[real_col, pred_col]].sum()
    under = int((weekly[pred_col] < weekly[real_col]).sum())
    return under, len(weekly)


def load_and_build_features() -> tuple[pd.DataFrame, int]:
    """Lee data/processed/semanal.parquet y construye las mismas variables
    estrictamente pasadas que src/modelo.py."""
    semanal_sql = SEMANAL_PARQUET.as_posix().replace("'", "''")
    con = duckdb.connect()
    try:
        df = con.execute(
            f"""
            SELECT semana, stock_code, CAST(unidades AS DOUBLE) AS unidades, periodo
            FROM read_parquet('{semanal_sql}')
            ORDER BY stock_code, semana
            """
        ).df()
    finally:
        con.close()

    df["semana"] = pd.to_datetime(df["semana"])
    df = df.sort_values(["stock_code", "semana"]).reset_index(drop=True)

    grp = df.groupby("stock_code", sort=False)["unidades"]

    df["ventas_lag_1"] = grp.shift(1)
    df["ventas_lag_2"] = grp.shift(2)
    df["ventas_lag_3"] = grp.shift(3)
    df["ventas_lag_4"] = grp.shift(4)
    df["ventas_lag_52"] = grp.shift(52)

    prev = grp.shift(1)
    df["promedio_4"] = prev.groupby(df["stock_code"]).transform(
        lambda s: s.rolling(4, min_periods=4).mean()
    )
    df["promedio_8"] = prev.groupby(df["stock_code"]).transform(
        lambda s: s.rolling(8, min_periods=8).mean()
    )
    df["promedio_13"] = prev.groupby(df["stock_code"]).transform(
        lambda s: s.rolling(13, min_periods=13).mean()
    )
    df["desviacion_4"] = prev.groupby(df["stock_code"]).transform(
        lambda s: s.rolling(4, min_periods=4).std()
    )

    df["semana_anio"] = df["semana"].dt.isocalendar().week.astype("int32")
    df["mes"] = df["semana"].dt.month.astype("int32")
    df["stock_code"] = df["stock_code"].astype(str)

    n_products = int(df["stock_code"].nunique())
    return df, n_products


def build_pipeline(alpha: float) -> Pipeline:
    numeric_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median", add_indicator=True)),
            ("scaler", StandardScaler()),
        ]
    )
    preprocessor = ColumnTransformer(
        transformers=[
            ("num", numeric_pipeline, NUMERIC_COLS),
            ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL_COLS),
        ]
    )
    return Pipeline(
        steps=[
            ("prep", preprocessor),
            ("model", Ridge(alpha=alpha, random_state=SEED)),
        ]
    )


def save_predictions_parquet(pred_df: pd.DataFrame) -> None:
    PREDS_LIN_PARQUET.parent.mkdir(parents=True, exist_ok=True)
    out_sql = PREDS_LIN_PARQUET.as_posix().replace("'", "''")
    export_df = pred_df.copy()
    export_df["stock_code"] = export_df["stock_code"].astype(str)

    con = duckdb.connect()
    try:
        con.register("pred_df", export_df)
        con.execute(
            f"""
            COPY (
                SELECT
                    CAST(semana AS DATE) AS semana,
                    stock_code,
                    periodo,
                    CAST(real AS DOUBLE) AS real,
                    CAST(prediccion AS DOUBLE) AS prediccion
                FROM pred_df
                ORDER BY stock_code, semana
            )
            TO '{out_sql}' (FORMAT PARQUET)
            """
        )
    finally:
        con.close()


def load_other_models_test_comparison() -> dict:
    """Lee predicciones.parquet y predicciones_inventario.parquet para comparar
    referencia, modelo.py (L1) y modelo_inventario.py (Tweedie) en prueba."""
    base_sql = PREDS_BASE_PARQUET.as_posix().replace("'", "''")
    inv_sql = PREDS_INV_PARQUET.as_posix().replace("'", "''")

    con = duckdb.connect()
    try:
        base_test = con.execute(
            f"""
            SELECT semana, stock_code, real, prediccion, referencia
            FROM read_parquet('{base_sql}')
            WHERE periodo = 'prueba'
            ORDER BY stock_code, semana
            """
        ).df()
        inv_test = con.execute(
            f"""
            SELECT semana, stock_code, real, prediccion
            FROM read_parquet('{inv_sql}')
            WHERE periodo = 'prueba'
            ORDER BY stock_code, semana
            """
        ).df()
    finally:
        con.close()

    ref_metrics = compute_metrics(base_test["real"], base_test["referencia"])
    ref_under, n_weeks = count_under_weeks(base_test, "real", "referencia")

    l1_metrics = compute_metrics(base_test["real"], base_test["prediccion"])
    l1_under, _ = count_under_weeks(base_test, "real", "prediccion")

    tw_metrics = compute_metrics(inv_test["real"], inv_test["prediccion"])
    tw_under, _ = count_under_weeks(inv_test, "real", "prediccion")

    return {
        "ref": {**ref_metrics, "under_weeks": ref_under, "total_weeks": n_weeks},
        "l1": {**l1_metrics, "under_weeks": l1_under, "total_weeks": n_weeks},
        "tweedie": {**tw_metrics, "under_weeks": tw_under, "total_weeks": n_weeks},
    }


def write_report(
    search_results: list[dict],
    best: dict,
    test_metrics: dict,
    lin_under_weeks: int,
    lin_total_weeks: int,
    others: dict,
    n_products: int,
    n_train: int,
    n_val: int,
    n_test: int,
    clipped_val: int,
    clipped_test: int,
) -> None:
    lines: list[str] = []
    lines.append("# Modelo de regresión lineal (Ridge)")
    lines.append("")
    lines.append(
        "Evaluación del modelo lineal Ridge (`scikit-learn`) a 1 semana vista sobre los mismos "
        "datos, variables, productos, periodos y métricas de `src/modelo.py`, generada "
        "automáticamente por `src/modelo_lineal.py`."
    )
    lines.append("")

    # 1. Validación
    lines.append("## 1. Búsqueda en validación")
    lines.append("")
    lines.append(
        f"- **Conjunto de datos:** `data/processed/semanal.parquet` (**{fmt_int(n_products)}** productos; "
        f"entrenamiento = **{fmt_int(n_train)}** filas, validación = **{fmt_int(n_val)}** filas, "
        f"prueba = **{fmt_int(n_test)}** filas)."
    )
    lines.append(
        "- **Preprocesamiento (ajustado solo en entrenamiento de cada etapa):** one-hot para "
        "`stock_code`, `semana_anio` y `mes`; imputación por mediana con indicador de faltante "
        "y estandarización para las variables numéricas."
    )
    lines.append(
        "- **Postprocesamiento:** predicciones negativas recortadas a `0` "
        f"(recortes aplicados: **{fmt_int(clipped_val)}** en validación y **{fmt_int(clipped_test)}** en prueba)."
    )
    lines.append("")

    lines.append("| `alpha` | WAPE (validación) | MAE (validación) | Sesgo (validación) |")
    lines.append("| ---: | ---: | ---: | ---: |")
    for r in search_results:
        is_best = r["alpha"] == best["alpha"]
        a_str = f"**{r['alpha']}**" if is_best else str(r["alpha"])
        w_str = (
            f"**{fmt_pct(r['val_metrics']['wape'])}**"
            if is_best
            else fmt_pct(r["val_metrics"]["wape"])
        )
        lines.append(
            f"| {a_str} | {w_str} | {fmt_float(r['val_metrics']['mae'])} | "
            f"{fmt_pct(r['val_metrics']['sesgo'], signed=True)} |"
        )
    lines.append("")

    # 2. Alpha elegido
    lines.append("## 2. Parámetro elegido")
    lines.append("")
    lines.append(
        f"- **`alpha` elegido (menor WAPE en validación):** `{best['alpha']}` "
        f"(WAPE = **{fmt_pct(best['val_metrics']['wape'])}**, "
        f"MAE = **{fmt_float(best['val_metrics']['mae'])}**, "
        f"sesgo = **{fmt_pct(best['val_metrics']['sesgo'], signed=True)}**)."
    )
    lines.append(
        f"- Con `alpha = {best['alpha']}` se reentrenó el pipeline completo una sola vez sobre "
        f"`entrenamiento + validación` (**{fmt_int(n_train + n_val)}** filas) y se evaluó una única vez en `prueba`."
    )
    lines.append("")

    # 3. Resultados en prueba
    lines.append("## 3. Resultados en prueba frente a referencia, `modelo.py` y Tweedie")
    lines.append("")
    lines.append(
        "> **Nota sobre independencia de la evaluación:** el periodo de prueba ya se había "
        "consultado previamente al evaluar modelos anteriores (`src/modelo.py` y "
        "`src/modelo_inventario.py`), por lo que este resultado es menos independiente que la "
        "evaluación inicial."
    )
    lines.append("")
    lines.append(
        "| Modelo | WAPE (prueba) | MAE (prueba) | Sesgo (prueba) | Semanas con total predicho < vendido |"
    )
    lines.append("| --- | ---: | ---: | ---: | ---: |")
    lines.append(
        f"| Referencia (promedio 4 semanas) | {fmt_pct(others['ref']['wape'])} | "
        f"{fmt_float(others['ref']['mae'])} | "
        f"{fmt_pct(others['ref']['sesgo'], signed=True)} | "
        f"{others['ref']['under_weeks']} de {others['ref']['total_weeks']} |"
    )
    lines.append(
        f"| `modelo.py` (LightGBM `regression_l1`) | {fmt_pct(others['l1']['wape'])} | "
        f"{fmt_float(others['l1']['mae'])} | "
        f"{fmt_pct(others['l1']['sesgo'], signed=True)} | "
        f"{others['l1']['under_weeks']} de {others['l1']['total_weeks']} |"
    )
    lines.append(
        f"| `modelo_inventario.py` (LightGBM `tweedie`) | {fmt_pct(others['tweedie']['wape'])} | "
        f"{fmt_float(others['tweedie']['mae'])} | "
        f"{fmt_pct(others['tweedie']['sesgo'], signed=True)} | "
        f"{others['tweedie']['under_weeks']} de {others['tweedie']['total_weeks']} |"
    )
    lines.append(
        f"| **`modelo_lineal.py` (Ridge `alpha={best['alpha']}`)** | **{fmt_pct(test_metrics['wape'])}** | "
        f"**{fmt_float(test_metrics['mae'])}** | "
        f"**{fmt_pct(test_metrics['sesgo'], signed=True)}** | "
        f"**{lin_under_weeks} de {lin_total_weeks}** |"
    )
    lines.append("")

    lines.append("## 4. Archivo generado")
    lines.append("")
    lines.append(
        "- `data/processed/predicciones_lineal.parquet`: columnas `semana`, `stock_code`, "
        "`periodo`, `real`, `prediccion` (validación y prueba)."
    )
    lines.append("")

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    df, n_products = load_and_build_features()

    train_df = df.loc[df["periodo"] == "entrenamiento"].copy()
    val_df = df.loc[df["periodo"] == "validación"].copy()
    test_df = df.loc[df["periodo"] == "prueba"].copy()

    search_results: list[dict] = []
    for alpha in ALPHA_GRID:
        pipe = build_pipeline(alpha)
        pipe.fit(train_df[FEATURE_COLS], train_df["unidades"])
        raw_val_pred = pipe.predict(val_df[FEATURE_COLS])
        clipped_val = int((raw_val_pred < 0).sum())
        val_pred = np.clip(raw_val_pred, 0.0, None)
        val_metrics = compute_metrics(
            val_df["unidades"], pd.Series(val_pred, index=val_df.index)
        )
        search_results.append(
            {
                "alpha": alpha,
                "val_metrics": val_metrics,
                "val_pred": val_pred,
                "clipped_val": clipped_val,
            }
        )

    # Elegir alpha con menor WAPE en validación
    best = min(search_results, key=lambda r: r["val_metrics"]["wape"])

    # Reentrenar con entrenamiento + validación y evaluar en prueba UNA sola vez
    train_val_df = df.loc[df["periodo"].isin(["entrenamiento", "validación"])].copy()
    final_pipe = build_pipeline(best["alpha"])
    final_pipe.fit(train_val_df[FEATURE_COLS], train_val_df["unidades"])

    raw_test_pred = final_pipe.predict(test_df[FEATURE_COLS])
    clipped_test = int((raw_test_pred < 0).sum())
    test_pred = np.clip(raw_test_pred, 0.0, None)
    test_metrics = compute_metrics(
        test_df["unidades"], pd.Series(test_pred, index=test_df.index)
    )

    test_eval_df = pd.DataFrame(
        {
            "semana": test_df["semana"],
            "real": test_df["unidades"],
            "prediccion": test_pred,
        }
    )
    lin_under_weeks, lin_total_weeks = count_under_weeks(
        test_eval_df, "real", "prediccion"
    )

    # Guardar data/processed/predicciones_lineal.parquet
    val_out = pd.DataFrame(
        {
            "semana": val_df["semana"],
            "stock_code": val_df["stock_code"],
            "periodo": val_df["periodo"],
            "real": val_df["unidades"],
            "prediccion": best["val_pred"],
        }
    )
    test_out = pd.DataFrame(
        {
            "semana": test_df["semana"],
            "stock_code": test_df["stock_code"],
            "periodo": test_df["periodo"],
            "real": test_df["unidades"],
            "prediccion": test_pred,
        }
    )
    save_predictions_parquet(pd.concat([val_out, test_out], ignore_index=True))

    # Comparación con referencia, modelo.py y Tweedie en prueba
    others = load_other_models_test_comparison()

    # Escribir docs/modelo_lineal.md
    write_report(
        search_results=search_results,
        best=best,
        test_metrics=test_metrics,
        lin_under_weeks=lin_under_weeks,
        lin_total_weeks=lin_total_weeks,
        others=others,
        n_products=n_products,
        n_train=len(train_df),
        n_val=len(val_df),
        n_test=len(test_df),
        clipped_val=best["clipped_val"],
        clipped_test=clipped_test,
    )

    print(f"Predicciones lineales guardadas en: {PREDS_LIN_PARQUET}")
    print(f"Reporte generado en: {REPORT_PATH}")


if __name__ == "__main__":
    main()
