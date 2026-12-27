from pathlib import Path

import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
SEMANAL_PARQUET = ROOT / "data" / "processed" / "semanal.parquet"
PREDICCIONES_PARQUET = ROOT / "data" / "processed" / "predicciones.parquet"
REPORT_PATH = ROOT / "docs" / "modelo.md"

NUM_LEAVES_GRID = [15, 31, 63]
LEARNING_RATE_GRID = [0.03, 0.1]
MAX_TREES = 2000
EARLY_STOPPING_ROUNDS = 100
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


def load_and_build_features() -> tuple[pd.DataFrame, list[str]]:
    """Lee data/processed/semanal.parquet y construye variables estrictamente
    con semanas anteriores a cada semana objetivo."""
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

    # Lags estrictamente pasados (nulo si no existe)
    df["ventas_lag_1"] = grp.shift(1)
    df["ventas_lag_2"] = grp.shift(2)
    df["ventas_lag_3"] = grp.shift(3)
    df["ventas_lag_4"] = grp.shift(4)
    df["ventas_lag_52"] = grp.shift(52)

    # Ventanas móviles calculadas solo con semanas anteriores (shift(1))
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

    # Variables de calendario
    df["semana_anio"] = df["semana"].dt.isocalendar().week.astype("int32")
    df["mes"] = df["semana"].dt.month.astype("int32")

    # Referencia: promedio de las 4 semanas anteriores
    df["referencia"] = df["promedio_4"]

    # stock_code como categoría fija
    categories = sorted(df["stock_code"].unique().tolist())
    df["stock_code"] = pd.Categorical(df["stock_code"], categories=categories)

    return df, categories


def make_lgb_params(num_leaves: int, learning_rate: float) -> dict:
    return {
        "objective": "regression_l1",
        "metric": "l1",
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
    PREDICCIONES_PARQUET.parent.mkdir(parents=True, exist_ok=True)
    out_sql = PREDICCIONES_PARQUET.as_posix().replace("'", "''")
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
                    CAST(prediccion AS DOUBLE) AS prediccion,
                    CAST(referencia AS DOUBLE) AS referencia
                FROM pred_df
                ORDER BY stock_code, semana
            )
            TO '{out_sql}' (FORMAT PARQUET)
            """
        )
    finally:
        con.close()


def write_report(
    search_results: list[dict],
    best: dict,
    metrics_val_model: dict,
    metrics_val_ref: dict,
    metrics_test_model: dict,
    metrics_test_ref: dict,
    importance_df: pd.DataFrame,
    n_products: int,
    n_train: int,
    n_val: int,
    n_test: int,
    clipped_val: int,
    clipped_test: int,
) -> None:
    lines: list[str] = []
    lines.append("# Modelo de predicción semanal (LightGBM)")
    lines.append("")
    lines.append(
        "Evaluación del modelo LightGBM a 1 semana vista sobre los mismos productos, periodos "
        "y métricas de `src/referencia.py`, generada automáticamente por `src/modelo.py`."
    )
    lines.append("")

    # 1. Configuración y búsqueda en validación
    lines.append("## 1. Configuración y selección de hiperparámetros")
    lines.append("")
    lines.append(
        f"- **Conjunto de datos:** `data/processed/semanal.parquet` (**{fmt_int(n_products)}** productos; "
        f"entrenamiento = **{fmt_int(n_train)}** filas, validación = **{fmt_int(n_val)}** filas, "
        f"prueba = **{fmt_int(n_test)}** filas)."
    )
    lines.append(
        f"- **Configuración fija:** `objective = regression_l1`, `seed = {SEED}`, `deterministic = true`, "
        f"early stopping en validación (máximo **{fmt_int(MAX_TREES)}** árboles, paciencia **{EARLY_STOPPING_ROUNDS}**)."
    )
    lines.append(
        "- **Postprocesamiento:** predicciones negativas recortadas a `0` "
        f"(recortes aplicados: **{fmt_int(clipped_val)}** en validación y **{fmt_int(clipped_test)}** en prueba)."
    )
    lines.append("")

    lines.append("| `num_leaves` | `learning_rate` | Árboles (`best_iteration`) | WAPE (validación) | MAE (validación) | Sesgo (validación) |")
    lines.append("| ---: | ---: | ---: | ---: | ---: | ---: |")
    for r in search_results:
        is_best = (
            r["num_leaves"] == best["num_leaves"]
            and r["learning_rate"] == best["learning_rate"]
        )
        leaves_str = f"**{r['num_leaves']}**" if is_best else str(r["num_leaves"])
        lr_str = f"**{r['learning_rate']}**" if is_best else str(r["learning_rate"])
        trees_str = f"**{fmt_int(r['best_iteration'])}**" if is_best else fmt_int(r["best_iteration"])
        wape_str = f"**{fmt_pct(r['val_metrics']['wape'])}**" if is_best else fmt_pct(r["val_metrics"]["wape"])
        lines.append(
            f"| {leaves_str} | {lr_str} | {trees_str} | {wape_str} | "
            f"{fmt_float(r['val_metrics']['mae'])} | {fmt_pct(r['val_metrics']['sesgo'], signed=True)} |"
        )
    lines.append("")
    lines.append(
        f"**Parámetros elegidos (menor WAPE en validación):** `num_leaves = {best['num_leaves']}`, "
        f"`learning_rate = {best['learning_rate']}`, `num_boost_round = {fmt_int(best['best_iteration'])}`. "
        f"Con esta configuración fija se reentrenó una sola vez sobre `entrenamiento + validación` "
        f"(**{fmt_int(n_train + n_val)}** filas) y se evaluó una única vez en `prueba`."
    )
    lines.append("")

    # 2. Comparación con la referencia
    lines.append("## 2. Resultados frente a la referencia")
    lines.append("")
    lines.append(
        "| Modelo | WAPE (validación) | MAE (validación) | Sesgo (validación) | "
        "WAPE (prueba) | MAE (prueba) | Sesgo (prueba) |"
    )
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    lines.append(
        f"| Referencia (promedio 4 semanas) | {fmt_pct(metrics_val_ref['wape'])} | "
        f"{fmt_float(metrics_val_ref['mae'])} | {fmt_pct(metrics_val_ref['sesgo'], signed=True)} | "
        f"{fmt_pct(metrics_test_ref['wape'])} | {fmt_float(metrics_test_ref['mae'])} | "
        f"{fmt_pct(metrics_test_ref['sesgo'], signed=True)} |"
    )
    lines.append(
        f"| **LightGBM (`regression_l1`)** | {fmt_pct(metrics_val_model['wape'])} | "
        f"{fmt_float(metrics_val_model['mae'])} | {fmt_pct(metrics_val_model['sesgo'], signed=True)} | "
        f"{fmt_pct(metrics_test_model['wape'])} | {fmt_float(metrics_test_model['mae'])} | "
        f"{fmt_pct(metrics_test_model['sesgo'], signed=True)} |"
    )
    lines.append("")

    diff_val_pp = (metrics_val_model["wape"] - metrics_val_ref["wape"]) * 100.0
    diff_test_pp = (metrics_test_model["wape"] - metrics_test_ref["wape"]) * 100.0
    beats_val = metrics_val_model["wape"] < metrics_val_ref["wape"]
    beats_test = metrics_test_model["wape"] < metrics_test_ref["wape"]

    if beats_val and beats_test:
        verdict = (
            f"El modelo LightGBM **supera a la referencia** en ambos periodos: reduce el WAPE en "
            f"**{abs(diff_val_pp):.2f} puntos porcentuales** en validación "
            f"({fmt_pct(metrics_val_model['wape'])} frente a {fmt_pct(metrics_val_ref['wape'])}) y en "
            f"**{abs(diff_test_pp):.2f} puntos porcentuales** en prueba "
            f"({fmt_pct(metrics_test_model['wape'])} frente a {fmt_pct(metrics_test_ref['wape'])})."
        )
    elif beats_val and not beats_test:
        verdict = (
            f"El modelo LightGBM **supera a la referencia en validación** "
            f"({diff_val_pp:+.2f} pp), pero **no supera a la referencia en prueba** "
            f"({fmt_pct(metrics_test_model['wape'])} frente a {fmt_pct(metrics_test_ref['wape'])}, "
            f"{diff_test_pp:+.2f} pp)."
        )
    elif not beats_val and beats_test:
        verdict = (
            f"El modelo LightGBM **no supera a la referencia en validación** "
            f"({fmt_pct(metrics_val_model['wape'])} frente a {fmt_pct(metrics_val_ref['wape'])}, "
            f"{diff_val_pp:+.2f} pp), aunque obtiene menor WAPE en prueba ({diff_test_pp:+.2f} pp)."
        )
    else:
        verdict = (
            f"El modelo LightGBM **no supera a la referencia** ni en validación "
            f"({fmt_pct(metrics_val_model['wape'])} frente a {fmt_pct(metrics_val_ref['wape'])}, "
            f"{diff_val_pp:+.2f} pp) ni en prueba "
            f"({fmt_pct(metrics_test_model['wape'])} frente a {fmt_pct(metrics_test_ref['wape'])}, "
            f"{diff_test_pp:+.2f} pp)."
        )

    lines.append(verdict)
    lines.append("")

    # 3. Importancia de variables
    lines.append("## 3. Importancia de variables (modelo final)")
    lines.append("")
    lines.append("| # | Variable | Ganancia (`gain`) | % Ganancia | Divisiones (`split`) |")
    lines.append("| ---: | --- | ---: | ---: | ---: |")
    for idx, row in importance_df.iterrows():
        lines.append(
            f"| {idx + 1} | `{row['variable']}` | {fmt_float(row['gain'])} | "
            f"{fmt_pct(row['gain_pct'])} | {fmt_int(row['split'])} |"
        )
    lines.append("")

    # 4. Limitaciones
    lines.append("## 4. Limitaciones")
    lines.append("")
    lines.append(
        "- **Ausencia de variables exógenas:** el modelo solo usa historial de unidades y calendario; "
        "no dispone de precios futuros, descuentos, promociones, quiebres de stock ni calendario de festivos."
    )
    lines.append(
        "- **Historial corto para estacionalidad anual:** al contar con 2 años exactos (104 semanas), "
        "`ventas_lag_52` es nulo durante el primer año de entrenamiento y solo se observa un ciclo anual previo."
    )
    lines.append(
        "- **Alta variabilidad por pedidos mayoristas:** la tienda incluye compradores mayoristas con "
        "picos puntuales difíciles de anticipar únicamente con rezagos semanales, lo que eleva el WAPE "
        "y tiende a generar sesgo negativo al optimizar pérdida L1 (mediana condicional)."
    )
    lines.append(
        "- **Cobertura limitada:** el modelo cubre los 100 productos de mayor ingreso con ventas en al menos "
        "90% de las semanas de entrenamiento; no incluye productos nuevos ni de demanda intermitente."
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
    for num_leaves in NUM_LEAVES_GRID:
        for learning_rate in LEARNING_RATE_GRID:
            params = make_lgb_params(num_leaves, learning_rate)
            model = lgb.train(
                params=params,
                train_set=train_set,
                num_boost_round=MAX_TREES,
                valid_sets=[val_set],
                valid_names=["validacion"],
                callbacks=[lgb.early_stopping(stopping_rounds=EARLY_STOPPING_ROUNDS, verbose=False)],
            )
            raw_val_pred = model.predict(
                val_df[FEATURE_COLS], num_iteration=model.best_iteration
            )
            clipped_val = int((raw_val_pred < 0).sum())
            val_pred = np.clip(raw_val_pred, 0.0, None)
            val_metrics = compute_metrics(val_df["unidades"], pd.Series(val_pred, index=val_df.index))

            search_results.append(
                {
                    "num_leaves": num_leaves,
                    "learning_rate": learning_rate,
                    "best_iteration": int(model.best_iteration),
                    "val_metrics": val_metrics,
                    "val_pred": val_pred,
                    "clipped_val": clipped_val,
                }
            )

    # Elegir por menor WAPE en validación
    best = min(search_results, key=lambda r: r["val_metrics"]["wape"])

    # Reentrenar con entrenamiento + validación usando los parámetros y árboles elegidos
    train_val_df = df.loc[df["periodo"].isin(["entrenamiento", "validación"])].copy()
    full_train_set = lgb.Dataset(
        train_val_df[FEATURE_COLS],
        label=train_val_df["unidades"],
        categorical_feature=["stock_code"],
    )
    final_params = make_lgb_params(best["num_leaves"], best["learning_rate"])
    final_model = lgb.train(
        params=final_params,
        train_set=full_train_set,
        num_boost_round=best["best_iteration"],
    )

    # Evaluar en prueba UNA sola vez
    raw_test_pred = final_model.predict(test_df[FEATURE_COLS])
    clipped_test = int((raw_test_pred < 0).sum())
    test_pred = np.clip(raw_test_pred, 0.0, None)

    metrics_val_model = best["val_metrics"]
    metrics_val_ref = compute_metrics(val_df["unidades"], val_df["referencia"])
    metrics_test_model = compute_metrics(
        test_df["unidades"], pd.Series(test_pred, index=test_df.index)
    )
    metrics_test_ref = compute_metrics(test_df["unidades"], test_df["referencia"])

    # Importancia de variables del modelo final
    gain_vals = final_model.feature_importance(importance_type="gain")
    split_vals = final_model.feature_importance(importance_type="split")
    total_gain = float(gain_vals.sum())
    importance_df = (
        pd.DataFrame(
            {
                "variable": FEATURE_COLS,
                "gain": gain_vals,
                "gain_pct": gain_vals / total_gain if total_gain > 0 else 0.0,
                "split": split_vals,
            }
        )
        .sort_values("gain", ascending=False)
        .reset_index(drop=True)
    )

    # Guardar data/processed/predicciones.parquet
    val_out = pd.DataFrame(
        {
            "semana": val_df["semana"],
            "stock_code": val_df["stock_code"].astype(str),
            "periodo": val_df["periodo"],
            "real": val_df["unidades"],
            "prediccion": best["val_pred"],
            "referencia": val_df["referencia"],
        }
    )
    test_out = pd.DataFrame(
        {
            "semana": test_df["semana"],
            "stock_code": test_df["stock_code"].astype(str),
            "periodo": test_df["periodo"],
            "real": test_df["unidades"],
            "prediccion": test_pred,
            "referencia": test_df["referencia"],
        }
    )
    pred_out = pd.concat([val_out, test_out], ignore_index=True)
    save_predictions_parquet(pred_out)

    # Escribir docs/modelo.md
    write_report(
        search_results=search_results,
        best=best,
        metrics_val_model=metrics_val_model,
        metrics_val_ref=metrics_val_ref,
        metrics_test_model=metrics_test_model,
        metrics_test_ref=metrics_test_ref,
        importance_df=importance_df,
        n_products=len(categories),
        n_train=len(train_df),
        n_val=len(val_df),
        n_test=len(test_df),
        clipped_val=best["clipped_val"],
        clipped_test=clipped_test,
    )

    print(f"Predicciones guardadas en: {PREDICCIONES_PARQUET}")
    print(f"Reporte generado en: {REPORT_PATH}")


if __name__ == "__main__":
    main()
