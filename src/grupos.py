from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler


ROOT = Path(__file__).resolve().parent.parent
SEMANAL_PARQUET = ROOT / "data" / "processed" / "semanal.parquet"
PREDS_LGB_PARQUET = ROOT / "data" / "processed" / "predicciones.parquet"
PREDS_TW_PARQUET = ROOT / "data" / "processed" / "predicciones_inventario.parquet"
PREDS_LIN_PARQUET = ROOT / "data" / "processed" / "predicciones_lineal.parquet"
GRUPOS_PARQUET = ROOT / "data" / "processed" / "grupos.parquet"
REPORT_PATH = ROOT / "docs" / "grupos.md"

FEATURE_COLS = ["volumen", "variabilidad", "sin_venta", "pico", "temporada"]
K_VALUES = [2, 3, 4, 5, 6]
CHOSEN_K = 3
SEED = 42


def fmt_int(n: int) -> str:
    return f"{int(n):,}"


def fmt_float(x: float, decimals: int = 2) -> str:
    return f"{float(x):,.{decimals}f}"


def fmt_pct(x: float, signed: bool = False) -> str:
    val = float(x) * 100.0
    if signed:
        return f"{val:+.2f}%"
    return f"{val:.2f}%"


def compute_product_features() -> pd.DataFrame:
    """Lee semanal.parquet (solo entrenamiento) y calcula las 5 variables por producto."""
    semanal_sql = SEMANAL_PARQUET.as_posix().replace("'", "''")
    con = duckdb.connect()
    try:
        train_df = con.execute(
            f"""
            SELECT semana, stock_code, CAST(unidades AS DOUBLE) AS unidades
            FROM read_parquet('{semanal_sql}')
            WHERE periodo = 'entrenamiento'
            ORDER BY stock_code, semana
            """
        ).df()
    finally:
        con.close()

    train_df["semana"] = pd.to_datetime(train_df["semana"])
    train_df["mes"] = train_df["semana"].dt.month

    rows = []
    for code, g in train_df.groupby("stock_code", sort=True):
        u = g["unidades"]
        mean_all = float(u.mean())
        std_sample = float(u.std(ddof=1))
        zero_prop = float((u == 0).mean())
        max_u = float(u.max())
        mean_sep_nov = float(g.loc[g["mes"].isin([9, 10, 11]), "unidades"].mean())

        rows.append(
            {
                "stock_code": str(code),
                "volumen": float(np.log1p(mean_all)),
                "variabilidad": std_sample / mean_all,
                "sin_venta": zero_prop,
                "pico": max_u / mean_all,
                "temporada": mean_sep_nov / mean_all,
            }
        )

    return pd.DataFrame(rows)


def cluster_products(
    features_df: pd.DataFrame,
) -> tuple[pd.DataFrame, list[dict]]:
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(features_df[FEATURE_COLS])

    silhouettes: list[dict] = []
    chosen_labels = None
    for k in K_VALUES:
        km = KMeans(n_clusters=k, n_init=20, random_state=SEED)
        labels = km.fit_predict(X_scaled)
        sil = float(silhouette_score(X_scaled, labels))
        silhouettes.append({"k": k, "silhouette": sil})
        if k == CHOSEN_K:
            chosen_labels = labels

    out = features_df.copy()
    out["cluster_id"] = chosen_labels

    # Asignación de nombres según promedios de pico y temporada
    cluster_means = out.groupby("cluster_id")[["pico", "temporada"]].mean()
    con_picos_id = int(cluster_means["pico"].idxmax())
    remaining = cluster_means.drop(index=con_picos_id)
    fin_anio_id = int(remaining["temporada"].idxmax())
    estables_id = int(remaining.drop(index=fin_anio_id).index[0])

    name_map = {
        con_picos_id: "Con picos",
        fin_anio_id: "Suben a fin de año",
        estables_id: "Estables",
    }
    out["grupo"] = out["cluster_id"].map(name_map)
    out = out[["stock_code", "grupo"] + FEATURE_COLS].sort_values(
        ["grupo", "stock_code"]
    ).reset_index(drop=True)
    return out, silhouettes


def save_grupos_parquet(grupos_df: pd.DataFrame) -> None:
    GRUPOS_PARQUET.parent.mkdir(parents=True, exist_ok=True)
    out_sql = GRUPOS_PARQUET.as_posix().replace("'", "''")
    con = duckdb.connect()
    try:
        con.register("grupos_df", grupos_df)
        con.execute(
            f"""
            COPY (
                SELECT
                    stock_code,
                    grupo,
                    CAST(volumen AS DOUBLE) AS volumen,
                    CAST(variabilidad AS DOUBLE) AS variabilidad,
                    CAST(sin_venta AS DOUBLE) AS sin_venta,
                    CAST(pico AS DOUBLE) AS pico,
                    CAST(temporada AS DOUBLE) AS temporada
                FROM grupos_df
                ORDER BY stock_code
            )
            TO '{out_sql}' (FORMAT PARQUET)
            """
        )
    finally:
        con.close()


def evaluate_test_by_group(grupos_df: pd.DataFrame) -> pd.DataFrame:
    """Calcula WAPE y sesgo en prueba por grupo para la referencia y los tres modelos."""
    lgb_sql = PREDS_LGB_PARQUET.as_posix().replace("'", "''")
    tw_sql = PREDS_TW_PARQUET.as_posix().replace("'", "''")
    lin_sql = PREDS_LIN_PARQUET.as_posix().replace("'", "''")
    grp_sql = GRUPOS_PARQUET.as_posix().replace("'", "''")

    con = duckdb.connect()
    try:
        df = con.execute(
            f"""
            SELECT
                g.grupo,
                COUNT(DISTINCT b.stock_code) AS n_productos,
                SUM(b.real) AS sum_real,
                SUM(ABS(b.real - b.referencia)) / SUM(b.real) AS wape_ref,
                SUM(b.referencia - b.real) / SUM(b.real) AS sesgo_ref,
                SUM(ABS(b.real - b.prediccion)) / SUM(b.real) AS wape_lgb,
                SUM(b.prediccion - b.real) / SUM(b.real) AS sesgo_lgb,
                SUM(ABS(b.real - t.prediccion)) / SUM(b.real) AS wape_tw,
                SUM(t.prediccion - b.real) / SUM(b.real) AS sesgo_tw,
                SUM(ABS(b.real - l.prediccion)) / SUM(b.real) AS wape_lin,
                SUM(l.prediccion - b.real) / SUM(b.real) AS sesgo_lin
            FROM read_parquet('{lgb_sql}') b
            INNER JOIN read_parquet('{tw_sql}') t
                ON b.semana = t.semana AND b.stock_code = t.stock_code
            INNER JOIN read_parquet('{lin_sql}') l
                ON b.semana = l.semana AND b.stock_code = l.stock_code
            INNER JOIN read_parquet('{grp_sql}') g
                ON b.stock_code = g.stock_code
            WHERE b.periodo = 'prueba'
            GROUP BY 1
            """
        ).df()
    finally:
        con.close()

    order = ["Estables", "Suben a fin de año", "Con picos"]
    df["ord"] = df["grupo"].map({name: i for i, name in enumerate(order)})
    return df.sort_values("ord").drop(columns=["ord"]).reset_index(drop=True)


def write_report(
    silhouettes: list[dict],
    grupos_df: pd.DataFrame,
    test_by_group: pd.DataFrame,
) -> None:
    order = ["Estables", "Suben a fin de año", "Con picos"]
    group_summary = (
        grupos_df.groupby("grupo")
        .agg(
            productos=("stock_code", "size"),
            volumen=("volumen", "mean"),
            variabilidad=("variabilidad", "mean"),
            sin_venta=("sin_venta", "mean"),
            pico=("pico", "mean"),
            temporada=("temporada", "mean"),
        )
        .reindex(order)
        .reset_index()
    )

    lines: list[str] = []
    lines.append("# Agrupación de productos (K-Means)")
    lines.append("")
    lines.append(
        "Segmentación de los productos a partir del periodo de entrenamiento de "
        "`data/processed/semanal.parquet` usando `StandardScaler` y `KMeans`, generada "
        "automáticamente por `src/grupos.py`."
    )
    lines.append("")

    # 1. Silueta
    lines.append("## 1. Coeficiente de silueta (`k` de 2 a 6)")
    lines.append("")
    lines.append("| `k` | Silueta |")
    lines.append("| ---: | ---: |")
    for item in silhouettes:
        is_chosen = item["k"] == CHOSEN_K
        k_str = f"**{item['k']}**" if is_chosen else str(item["k"])
        s_str = (
            f"**{fmt_float(item['silhouette'], 4)}**"
            if is_chosen
            else fmt_float(item["silhouette"], 4)
        )
        lines.append(f"| {k_str} | {s_str} |")
    lines.append("")
    lines.append(
        "Se elige **`k = 3`** por interpretación de negocio: separa de forma clara tres "
        "comportamientos distintos de demanda (**Con picos**, **Suben a fin de año** y "
        "**Estables**), aunque otros valores de `k` obtengan una silueta distinta."
    )
    lines.append("")

    # 2. Tamaño y promedios por grupo
    lines.append("## 2. Tamaño y promedios por grupo (entrenamiento)")
    lines.append("")
    lines.append(
        "| Grupo | Productos | `volumen` | `variabilidad` | `sin_venta` | `pico` | `temporada` |"
    )
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for _, row in group_summary.iterrows():
        lines.append(
            f"| {row['grupo']} | {fmt_int(row['productos'])} | "
            f"{fmt_float(row['volumen'])} | {fmt_float(row['variabilidad'])} | "
            f"{fmt_pct(row['sin_venta'])} | {fmt_float(row['pico'])} | "
            f"{fmt_float(row['temporada'])} |"
        )
    lines.append("")
    lines.append(
        "- **`volumen`**: $\\ln(1 + \\text{promedio semanal de unidades})$."
    )
    lines.append(
        "- **`variabilidad`**: desviación estándar muestral dividida por el promedio semanal."
    )
    lines.append("- **`sin_venta`**: proporción de semanas en cero durante entrenamiento.")
    lines.append("- **`pico`**: máximo semanal dividido por el promedio semanal.")
    lines.append(
        "- **`temporada`**: promedio de semanas de septiembre a noviembre dividido por el promedio general."
    )
    lines.append("")

    # 3. Resultados en prueba por grupo
    lines.append("## 3. Desempeño en prueba por grupo")
    lines.append("")
    lines.append("### WAPE en prueba")
    lines.append("")
    lines.append(
        "| Grupo | Productos | Referencia (4 sem.) | LightGBM (`modelo.py`) | LightGBM Tweedie | Regresión lineal (Ridge) |"
    )
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: |")
    for _, row in test_by_group.iterrows():
        lines.append(
            f"| {row['grupo']} | {fmt_int(row['n_productos'])} | "
            f"{fmt_pct(row['wape_ref'])} | {fmt_pct(row['wape_lgb'])} | "
            f"{fmt_pct(row['wape_tw'])} | {fmt_pct(row['wape_lin'])} |"
        )
    lines.append("")

    lines.append("### Sesgo en prueba")
    lines.append("")
    lines.append(
        "| Grupo | Productos | Referencia (4 sem.) | LightGBM (`modelo.py`) | LightGBM Tweedie | Regresión lineal (Ridge) |"
    )
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: |")
    for _, row in test_by_group.iterrows():
        lines.append(
            f"| {row['grupo']} | {fmt_int(row['n_productos'])} | "
            f"{fmt_pct(row['sesgo_ref'], signed=True)} | "
            f"{fmt_pct(row['sesgo_lgb'], signed=True)} | "
            f"{fmt_pct(row['sesgo_tw'], signed=True)} | "
            f"{fmt_pct(row['sesgo_lin'], signed=True)} |"
        )
    lines.append("")

    lines.append("## 4. Archivo generado")
    lines.append("")
    lines.append(
        "- `data/processed/grupos.parquet`: columnas `stock_code`, `grupo`, `volumen`, "
        "`variabilidad`, `sin_venta`, `pico`, `temporada`."
    )
    lines.append("")

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    features_df = compute_product_features()
    grupos_df, silhouettes = cluster_products(features_df)
    save_grupos_parquet(grupos_df)
    test_by_group = evaluate_test_by_group(grupos_df)
    write_report(
        silhouettes=silhouettes,
        grupos_df=grupos_df,
        test_by_group=test_by_group,
    )
    print(f"Grupos guardados en: {GRUPOS_PARQUET}")
    print(f"Reporte generado en: {REPORT_PATH}")


if __name__ == "__main__":
    main()
