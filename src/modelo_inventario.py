from pathlib import Path
import sys

import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
SEMANAL_PARQUET = ROOT / "data" / "processed" / "semanal.parquet"
PREDS_BASE_PARQUET = ROOT / "data" / "processed" / "predicciones.parquet"
PREDS_INV_PARQUET = ROOT / "data" / "processed" / "predicciones_inventario.parquet"
REPORT_PATH = ROOT / "docs" / "modelo_inventario.md"

TWEEDIE_POWER_GRID = [1.2, 1.5, 1.8]
NUM_LEAVES_GRID = [15, 31, 63]
LEARNING_RATE_GRID = [0.03, 0.1]
MAX_TREES = 2000
EARLY_STOPPING_ROUNDS = 100
BIAS_LIMIT = 0.10
SEED = 42

FEATURE_COLS = [
    "ventas_lag_1",
    "ventas_lag_2",
    "ventas_lag_3",
    "ventas_lag_4",
    "ventas_lag_52",
    "promedio_4",
    "promedio_8",
    "promedio_13",
    "desviacion_4",
    "semana_anio",
    "mes",
    "stock_code",
]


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


def load_and_build_features() -> tuple[pd.DataFrame, list[str]]:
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

    categories = sorted(df["stock_code"].unique().tolist())
    df["stock_code"] = pd.Categorical(df["stock_code"], categories=categories)

    return df, categories


def make_lgb_params(
    tweedie_variance_power: float, num_leaves: int, learning_rate: float
) -> dict:
    return {
        "objective": "tweedie",
        "metric": "tweedie",
        "tweedie_variance_power": tweedie_variance_power,
        "num_leaves": num_leaves,
        "learning_rate": learning_rate,
        "seed": SEED,
        "feature_fraction_seed": SEED,
        "bagging_seed": SEED,
        "data_random_seed": SEED,
        "deterministic": True,
        "force_row_wise": True,
        "num_threads": 1,
        "verbosity": -1,
    }


def save_predictions_parquet(pred_df: pd.DataFrame) -> None:
    PREDS_INV_PARQUET.parent.mkdir(parents=True, exist_ok=True)
    out_sql = PREDS_INV_PARQUET.as_posix().replace("'", "''")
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


def load_baseline_test_comparison() -> dict:
    """Lee data/processed/predicciones.parquet para calcular las métricas de prueba
    de modelo.py (L1) y de la referencia (promedio 4 semanas)."""
    base_sql = PREDS_BASE_PARQUET.as_posix().replace("'", "''")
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
    finally:
        con.close()

    l1_metrics = compute_metrics(base_test["real"], base_test["prediccion"])
    l1_under, n_weeks = count_under_weeks(base_test, "real", "prediccion")

    ref_metrics = compute_metrics(base_test["real"], base_test["referencia"])
    ref_under, _ = count_under_weeks(base_test, "real", "referencia")

    return {
        "l1": {**l1_metrics, "under_weeks": l1_under, "total_weeks": n_weeks},
        "ref": {**ref_metrics, "under_weeks": ref_under, "total_weeks": n_weeks},
    }


def format_validation_table(search_results: list[dict], best: dict | None) -> list[str]:
    lines = [
        "| `tweedie_variance_power` | `num_leaves` | `learning_rate` | Árboles (`best_iteration`) | WAPE (validación) | MAE (validación) | Sesgo (validación) | Cumple `\\|sesgo\\| <= 10%` |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |",
    ]
    for r in search_results:
        is_best = (
            best is not None
            and r["tweedie_variance_power"] == best["tweedie_variance_power"]
            and r["num_leaves"] == best["num_leaves"]
            and r["learning_rate"] == best["learning_rate"]
        )
        p_str = (
            f"**{r['tweedie_variance_power']}**"
            if is_best
            else str(r["tweedie_variance_power"])
        )
        l_str = f"**{r['num_leaves']}**" if is_best else str(r["num_leaves"])
        lr_str = f"**{r['learning_rate']}**" if is_best else str(r["learning_rate"])
        it_str = f"**{fmt_int(r['best_iteration'])}**" if is_best else fmt_int(r["best_iteration"])
        wape_str = (
            f"**{fmt_pct(r['val_metrics']['wape'])}**"
            if is_best
            else fmt_pct(r["val_metrics"]["wape"])
        )
        mae_str = fmt_float(r["val_metrics"]["mae"])
        bias_str = fmt_pct(r["val_metrics"]["sesgo"], signed=True)
        ok_str = "Sí" if r["meets_bias"] else "No"
        lines.append(
            f"| {p_str} | {l_str} | {lr_str} | {it_str} | {wape_str} | {mae_str} | {bias_str} | {ok_str} |"
        )
    return lines


def write_report(
    search_results: list[dict],
    best: dict,
    test_inv_metrics: dict,
    inv_under_weeks: int,
    inv_total_weeks: int,
    baseline_test: dict,
    n_products: int,
    n_train: int,
    n_val: int,
    n_test: int,
) -> None:
    lines: list[str] = []
    lines.append("# Modelo para inventario (LightGBM Tweedie)")
    lines.append("")
    lines.append(
        "Evaluación del modelo LightGBM con objetivo Tweedie a 1 semana vista sobre los mismos "
        "datos, variables, productos, periodos y métricas de `src/modelo.py`, generada "
        "automáticamente por `src/modelo_inventario.py`."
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
        f"- **Configuración fija:** `objective = tweedie`, `metric = tweedie`, `seed = {SEED}`, "
        f"`deterministic = true`, early stopping en validación (máximo **{fmt_int(MAX_TREES)}** "
        f"árboles, paciencia **{EARLY_STOPPING_ROUNDS}**)."
    )
    lines.append(
        f"- **Criterio de selección (solo validación):** menor WAPE entre las combinaciones con "
        f"sesgo entre **-{int(BIAS_LIMIT * 100)}%** y **+{int(BIAS_LIMIT * 100)}%**."
    )
    lines.append("")
    lines.extend(format_validation_table(search_results, best))
    lines.append("")

    # 2. Parámetros elegidos
    lines.append("## 2. Parámetros elegidos")
    lines.append("")
    lines.append(
        f"- `tweedie_variance_power = {best['tweedie_variance_power']}`"
    )
    lines.append(f"- `num_leaves = {best['num_leaves']}`")
    lines.append(f"- `learning_rate = {best['learning_rate']}`")
    lines.append(f"- `num_boost_round = {fmt_int(best['best_iteration'])}`")
    lines.append(
        f"- En validación: WAPE = **{fmt_pct(best['val_metrics']['wape'])}**, "
        f"MAE = **{fmt_float(best['val_metrics']['mae'])}**, "
        f"sesgo = **{fmt_pct(best['val_metrics']['sesgo'], signed=True)}**."
    )
    lines.append("")
    lines.append(
        f"Con estos parámetros fijos se reentrenó una sola vez sobre `entrenamiento + validación` "
        f"(**{fmt_int(n_train + n_val)}** filas) y se evaluó una única vez en `prueba`."
    )
    lines.append("")

    # 3. Resultados en prueba
    lines.append("## 3. Resultados en prueba frente a `modelo.py` y la referencia")
    lines.append("")
    lines.append(
        "> **Nota sobre independencia de la evaluación:** el periodo de prueba ya se había "
        "consultado previamente al evaluar el primer modelo (`src/modelo.py`), por lo que este "
        "resultado es menos independiente que la evaluación inicial."
    )
    lines.append("")
    lines.append(
        "| Modelo | WAPE (prueba) | MAE (prueba) | Sesgo (prueba) | Semanas con total predicho < vendido |"
    )
    lines.append("| --- | ---: | ---: | ---: | ---: |")
    lines.append(
        f"| Referencia (promedio 4 semanas) | {fmt_pct(baseline_test['ref']['wape'])} | "
        f"{fmt_float(baseline_test['ref']['mae'])} | "
        f"{fmt_pct(baseline_test['ref']['sesgo'], signed=True)} | "
        f"{baseline_test['ref']['under_weeks']} de {baseline_test['ref']['total_weeks']} |"
    )
    lines.append(
        f"| `modelo.py` (LightGBM `regression_l1`) | {fmt_pct(baseline_test['l1']['wape'])} | "
        f"{fmt_float(baseline_test['l1']['mae'])} | "
        f"{fmt_pct(baseline_test['l1']['sesgo'], signed=True)} | "
        f"{baseline_test['l1']['under_weeks']} de {baseline_test['l1']['total_weeks']} |"
    )
    lines.append(
        f"| **`modelo_inventario.py` (LightGBM `tweedie`)** | **{fmt_pct(test_inv_metrics['wape'])}** | "
        f"**{fmt_float(test_inv_metrics['mae'])}** | "
        f"**{fmt_pct(test_inv_metrics['sesgo'], signed=True)}** | "
        f"**{inv_under_weeks} de {inv_total_weeks}** |"
    )
    lines.append("")

    lines.append("## 4. Archivo generado")
    lines.append("")
    lines.append(
        "- `data/processed/predicciones_inventario.parquet`: columnas `semana`, `stock_code`, "
        "`periodo`, `real`, `prediccion` (validación y prueba)."
    )
    lines.append("")

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    df, categories = load_and_build_features()

    train_df = df.loc[df["periodo"] == "entrenamiento"].copy()
    val_df = df.loc[df["periodo"] == "validación"].copy()
    test_df = df.loc[df["periodo"] == "prueba"].copy()

    train_set = lgb.Dataset(
        train_df[FEATURE_COLS],
        label=train_df["unidades"],
        categorical_feature=["stock_code"],
        free_raw_data=False,
    )
    val_set = lgb.Dataset(
        val_df[FEATURE_COLS],
        label=val_df["unidades"],
        categorical_feature=["stock_code"],
        reference=train_set,
        free_raw_data=False,
    )

    search_results: list[dict] = []
    for power in TWEEDIE_POWER_GRID:
        for num_leaves in NUM_LEAVES_GRID:
            for learning_rate in LEARNING_RATE_GRID:
                params = make_lgb_params(power, num_leaves, learning_rate)
                model = lgb.train(
                    params=params,
                    train_set=train_set,
                    num_boost_round=MAX_TREES,
                    valid_sets=[val_set],
                    valid_names=["validacion"],
                    callbacks=[
                        lgb.early_stopping(
                            stopping_rounds=EARLY_STOPPING_ROUNDS, verbose=False
                        )
                    ],
                )
                val_pred = np.clip(
                    model.predict(val_df[FEATURE_COLS], num_iteration=model.best_iteration),
                    0.0,
                    None,
                )
                val_metrics = compute_metrics(
                    val_df["unidades"], pd.Series(val_pred, index=val_df.index)
                )
                meets_bias = -BIAS_LIMIT <= val_metrics["sesgo"] <= BIAS_LIMIT

                search_results.append(
                    {
                        "tweedie_variance_power": power,
                        "num_leaves": num_leaves,
                        "learning_rate": learning_rate,
                        "best_iteration": int(model.best_iteration),
                        "val_metrics": val_metrics,
                        "meets_bias": meets_bias,
                        "val_pred": val_pred,
                    }
                )

    eligible = [r for r in search_results if r["meets_bias"]]
    if not eligible:
        print(
            "NINGUNA COMBINACIÓN CUMPLE CON SESGO ENTRE -10% Y +10% EN VALIDACIÓN.",
            file=sys.stderr,
        )
        print("\n".join(format_validation_table(search_results, None)))
        sys.exit(1)

    best = min(eligible, key=lambda r: r["val_metrics"]["wape"])

    # Reentrenar con entrenamiento + validación usando los parámetros y árboles elegidos
    train_val_df = df.loc[df["periodo"].isin(["entrenamiento", "validación"])].copy()
    full_train_set = lgb.Dataset(
        train_val_df[FEATURE_COLS],
        label=train_val_df["unidades"],
        categorical_feature=["stock_code"],
    )
    final_params = make_lgb_params(
        best["tweedie_variance_power"], best["num_leaves"], best["learning_rate"]
    )
    final_model = lgb.train(
        params=final_params,
        train_set=full_train_set,
        num_boost_round=best["best_iteration"],
    )

    # Evaluar en prueba UNA sola vez
    test_pred = np.clip(final_model.predict(test_df[FEATURE_COLS]), 0.0, None)
    test_inv_metrics = compute_metrics(
        test_df["unidades"], pd.Series(test_pred, index=test_df.index)
    )

    test_eval_df = pd.DataFrame(
        {
            "semana": test_df["semana"],
            "real": test_df["unidades"],
            "prediccion": test_pred,
        }
    )
    inv_under_weeks, inv_total_weeks = count_under_weeks(
        test_eval_df, "real", "prediccion"
    )

    # Guardar data/processed/predicciones_inventario.parquet
    val_out = pd.DataFrame(
        {
            "semana": val_df["semana"],
            "stock_code": val_df["stock_code"].astype(str),
            "periodo": val_df["periodo"],
            "real": val_df["unidades"],
            "prediccion": best["val_pred"],
        }
    )
    test_out = pd.DataFrame(
        {
            "semana": test_df["semana"],
            "stock_code": test_df["stock_code"].astype(str),
            "periodo": test_df["periodo"],
            "real": test_df["unidades"],
            "prediccion": test_pred,
        }
    )
    save_predictions_parquet(pd.concat([val_out, test_out], ignore_index=True))

    # Comparación con modelo.py y referencia en prueba
    baseline_test = load_baseline_test_comparison()

    # Escribir docs/modelo_inventario.md
    write_report(
        search_results=search_results,
        best=best,
        test_inv_metrics=test_inv_metrics,
        inv_under_weeks=inv_under_weeks,
        inv_total_weeks=inv_total_weeks,
        baseline_test=baseline_test,
        n_products=len(categories),
        n_train=len(train_df),
        n_val=len(val_df),
        n_test=len(test_df),
    )

    print(f"Predicciones de inventario guardadas en: {PREDS_INV_PARQUET}")
    print(f"Reporte generado en: {REPORT_PATH}")


if __name__ == "__main__":
    main()
