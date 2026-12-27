from collections import defaultdict
from pathlib import Path
import re
import sys

import duckdb
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "raw" / "online_retail_II.xlsx"
PROCESSED_DIR = ROOT / "data" / "processed"
VENTAS_PARQUET = PROCESSED_DIR / "ventas_limpias.parquet"
DEMANDA_PARQUET = PROCESSED_DIR / "demanda_diaria.parquet"
REPORT_PATH = ROOT / "docs" / "limpieza.md"

SHEET_1 = "Year 2009-2010"
SHEET_2 = "Year 2010-2011"
OVERLAP_START = pd.Timestamp("2010-12-01")

PRODUCT_CODE_PATTERN = re.compile(r"^\d{5}[A-Z]*$")

EXCLUDED_EXACT_CODES = {
    "POST",
    "DOT",
    "M",
    "C2",
    "D",
    "S",
    "BANK CHARGES",
    "ADJUST",
    "ADJUST2",
    "AMAZONFEE",
    "CRUK",
    "B",
}
EXCLUDED_PREFIXES = ("TEST", "GIFT_")


def fmt_int(n: int) -> str:
    return f"{int(n):,}"


def fmt_float(x: float) -> str:
    return f"{float(x):,.2f}"


def fmt_pct(part: int, total: int) -> str:
    if total == 0:
        return "0.00%"
    return f"{(part / total) * 100:.2f}%"


def _normalize_for_comparison(df: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    for col in df.columns:
        if pd.api.types.is_object_dtype(df[col]) or pd.api.types.is_string_dtype(df[col]):
            out[col] = df[col].map(lambda x: None if pd.isna(x) else str(x))
        else:
            out[col] = df[col]
    return out


def verify_and_remove_overlap(
    df1: pd.DataFrame, df2: pd.DataFrame
) -> tuple[pd.DataFrame, int]:
    """Regla 1: verifica que las filas desde 2010-12-01 en SHEET_1 sean idénticas
    a las del mismo rango en SHEET_2 (como multiconjunto). Si difieren, detiene la ejecución."""
    d1 = pd.to_datetime(df1["InvoiceDate"])
    d2 = pd.to_datetime(df2["InvoiceDate"])

    overlap_end = d1.max()
    mask_1 = d1 >= OVERLAP_START
    mask_2 = (d2 >= OVERLAP_START) & (d2 <= overlap_end)

    s1 = _normalize_for_comparison(df1.loc[mask_1])
    s2 = _normalize_for_comparison(df2.loc[mask_2])

    vc1 = s1.value_counts(dropna=False)
    vc2 = s2.value_counts(dropna=False)

    all_idx = vc1.index.union(vc2.index)
    c1 = vc1.reindex(all_idx, fill_value=0)
    c2 = vc2.reindex(all_idx, fill_value=0)
    diff_mask = c1 != c2

    if diff_mask.any():
        diff_df = pd.DataFrame(
            {
                f"en_{SHEET_1}": c1[diff_mask],
                f"en_{SHEET_2}": c2[diff_mask],
            }
        )
        print(
            "ERROR: Las filas solapadas desde 2010-12-01 NO son idénticas entre ambas hojas.",
            file=sys.stderr,
        )
        print(f"Total de filas distintas (combinaciones únicas): {len(diff_df)}", file=sys.stderr)
        print(diff_df.head(20).to_string(), file=sys.stderr)
        sys.exit(1)

    removed = int(mask_1.sum())
    df1_clean = df1.loc[~mask_1].copy()
    combined = pd.concat([df1_clean, df2], ignore_index=True)
    return combined, removed


def match_cancellations(df: pd.DataFrame) -> tuple[pd.DataFrame, int, int]:
    """Regla 5: por cada fila con Quantity < 0 y Customer ID, busca una venta sin emparejar
    con mismo Customer ID, StockCode y Price, cantidad igual en positivo y fecha anterior o igual
    (la más reciente). Elimina ambas."""
    has_cust = df["Customer ID"].notna()
    sales_mask = has_cust & (df["Quantity"] > 0)
    cancels_mask = has_cust & (df["Quantity"] < 0)

    # Agrupar ventas y anulaciones por (Customer ID, StockCode, Price, abs(Quantity))
    sales_by_key: dict[tuple, list[tuple[pd.Timestamp, int]]] = defaultdict(list)
    sales_sub = df.loc[sales_mask, ["Customer ID", "StockCode", "Price", "Quantity", "InvoiceDate"]]
    for idx, cid, code, price, qty, dt in sales_sub.itertuples(index=True, name=None):
        key = (cid, code, round(float(price), 6), int(qty))
        sales_by_key[key].append((dt, idx))

    cancels_by_key: dict[tuple, list[tuple[pd.Timestamp, int]]] = defaultdict(list)
    cancels_sub = df.loc[
        cancels_mask, ["Customer ID", "StockCode", "Price", "Quantity", "InvoiceDate"]
    ]
    for idx, cid, code, price, qty, dt in cancels_sub.itertuples(index=True, name=None):
        key = (cid, code, round(float(price), 6), int(-qty))
        cancels_by_key[key].append((dt, idx))

    to_drop: set[int] = set()
    matched_pairs = 0

    for key, cancels in cancels_by_key.items():
        sales = sales_by_key.get(key)
        if not sales:
            continue

        # Orden cronológico ascendente (desempate por orden original de fila)
        sales.sort(key=lambda x: (x[0], x[1]))
        cancels.sort(key=lambda x: (x[0], x[1]))
        used = [False] * len(sales)

        for c_dt, c_idx in cancels:
            # Buscar la venta sin emparejar más reciente con s_dt <= c_dt
            best_pos = -1
            for pos in range(len(sales) - 1, -1, -1):
                if used[pos]:
                    continue
                if sales[pos][0] <= c_dt:
                    best_pos = pos
                    break
            if best_pos != -1:
                used[best_pos] = True
                to_drop.add(sales[best_pos][1])
                to_drop.add(c_idx)
                matched_pairs += 1

    if to_drop:
        df_out = df.drop(index=to_drop).reset_index(drop=True)
    else:
        df_out = df.reset_index(drop=True)

    return df_out, matched_pairs, len(to_drop)


def prepare_for_duckdb(df: pd.DataFrame) -> pd.DataFrame:
    """Normaliza tipos de columnas antes de exportar a Parquet con DuckDB."""
    out = df.copy()
    out["Invoice"] = out["Invoice"].astype(str).str.strip()
    out["StockCode"] = out["StockCode"].astype(str)
    out["Description"] = out["Description"].map(
        lambda x: None if pd.isna(x) else str(x).strip()
    )
    out["Quantity"] = out["Quantity"].astype("int64")
    out["InvoiceDate"] = pd.to_datetime(out["InvoiceDate"])
    out["Price"] = out["Price"].astype("float64")
    out["Customer ID"] = out["Customer ID"].astype("Int64")
    out["Country"] = out["Country"].map(lambda x: None if pd.isna(x) else str(x).strip())
    return out


def export_with_duckdb(df: pd.DataFrame) -> dict:
    """Escribe ventas_limpias.parquet y genera demanda_diaria.parquet con SQL en DuckDB."""
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    ventas_sql_path = VENTAS_PARQUET.as_posix().replace("'", "''")
    demanda_sql_path = DEMANDA_PARQUET.as_posix().replace("'", "''")

    con = duckdb.connect()
    try:
        con.register("ventas_df", df)

        con.execute(
            f"""
            COPY (
                SELECT
                    Invoice,
                    StockCode,
                    Description,
                    Quantity,
                    InvoiceDate,
                    Price,
                    "Customer ID",
                    Country
                FROM ventas_df
            )
            TO '{ventas_sql_path}' (FORMAT PARQUET)
            """
        )

        con.execute(
            f"""
            COPY (
                SELECT
                    CAST(InvoiceDate AS DATE) AS fecha,
                    StockCode AS stock_code,
                    CAST(SUM(Quantity) AS BIGINT) AS unidades,
                    ROUND(SUM(Quantity * Price), 2) AS ingresos
                FROM read_parquet('{ventas_sql_path}')
                GROUP BY 1, 2
                ORDER BY fecha, stock_code
            )
            TO '{demanda_sql_path}' (FORMAT PARQUET)
            """
        )

        ventas_stats = con.execute(
            f"""
            SELECT
                COUNT(*) AS filas,
                COUNT(DISTINCT StockCode) AS productos,
                MIN(InvoiceDate) AS fecha_min,
                MAX(InvoiceDate) AS fecha_max,
                CAST(SUM(Quantity) AS BIGINT) AS unidades,
                ROUND(SUM(Quantity * Price), 2) AS ingresos,
                SUM(CASE WHEN "Customer ID" IS NULL THEN 1 ELSE 0 END) AS sin_customer_id
            FROM read_parquet('{ventas_sql_path}')
            """
        ).fetchone()

        demanda_stats = con.execute(
            f"""
            SELECT
                COUNT(*) AS filas,
                COUNT(DISTINCT fecha) AS dias,
                COUNT(DISTINCT stock_code) AS productos,
                MIN(fecha) AS fecha_min,
                MAX(fecha) AS fecha_max,
                CAST(SUM(unidades) AS BIGINT) AS unidades,
                ROUND(SUM(ingresos), 2) AS ingresos
            FROM read_parquet('{demanda_sql_path}')
            """
        ).fetchone()
    finally:
        con.close()

    return {
        "ventas": {
            "filas": ventas_stats[0],
            "productos": ventas_stats[1],
            "fecha_min": ventas_stats[2],
            "fecha_max": ventas_stats[3],
            "unidades": ventas_stats[4],
            "ingresos": ventas_stats[5],
            "sin_customer_id": ventas_stats[6],
        },
        "demanda": {
            "filas": demanda_stats[0],
            "dias": demanda_stats[1],
            "productos": demanda_stats[2],
            "fecha_min": demanda_stats[3],
            "fecha_max": demanda_stats[4],
            "unidades": demanda_stats[5],
            "ingresos": demanda_stats[6],
        },
    }


def write_report(
    initial_rows: int,
    rule_counts: list[dict],
    final_rows: int,
    matched_pairs: int,
    non_standard_kept: pd.DataFrame,
    stats: dict,
) -> None:
    total_removed = initial_rows - final_rows
    lines: list[str] = []

    lines.append("# Reporte de limpieza de datos")
    lines.append("")
    lines.append(
        "Resumen generado automáticamente por `src/limpiar.py` a partir de "
        "`data/raw/online_retail_II.xlsx` (sin modificar los datos originales)."
    )
    lines.append("")

    lines.append("## 1. Resumen general")
    lines.append("")
    lines.append("| Métrica | Valor |")
    lines.append("| --- | ---: |")
    lines.append(f"| Filas iniciales (ambas hojas) | {fmt_int(initial_rows)} |")
    lines.append(f"| Filas eliminadas en total | {fmt_int(total_removed)} ({fmt_pct(total_removed, initial_rows)}) |")
    lines.append(f"| Filas finales (`ventas_limpias.parquet`) | {fmt_int(final_rows)} ({fmt_pct(final_rows, initial_rows)}) |")
    lines.append(f"| Filas finales sin `Customer ID` (conservadas) | {fmt_int(stats['ventas']['sin_customer_id'])} ({fmt_pct(stats['ventas']['sin_customer_id'], final_rows)}) |")
    lines.append(f"| Productos únicos (`StockCode`) | {fmt_int(stats['ventas']['productos'])} |")
    lines.append(f"| Rango de fechas | {stats['ventas']['fecha_min']} a {stats['ventas']['fecha_max']} |")
    lines.append(f"| Unidades totales | {fmt_int(stats['ventas']['unidades'])} |")
    lines.append(f"| Ingresos totales | {fmt_float(stats['ventas']['ingresos'])} |")
    lines.append("")

    lines.append("## 2. Filas eliminadas por regla")
    lines.append("")
    lines.append("| # | Regla | Filas antes | Filas eliminadas | % sobre inicial | Filas después |")
    lines.append("| ---: | --- | ---: | ---: | ---: | ---: |")
    for item in rule_counts:
        lines.append(
            f"| {item['num']} | {item['desc']} | {fmt_int(item['before'])} | "
            f"{fmt_int(item['removed'])} | {fmt_pct(item['removed'], initial_rows)} | "
            f"{fmt_int(item['after'])} |"
        )
    lines.append(
        f"| **Total** | **Limpieza completa** | **{fmt_int(initial_rows)}** | "
        f"**{fmt_int(total_removed)}** | **{fmt_pct(total_removed, initial_rows)}** | "
        f"**{fmt_int(final_rows)}** |"
    )
    lines.append("")
    lines.append(
        f"- **Regla 1 (solapamiento):** se verificó que las {fmt_int(rule_counts[0]['removed'])} "
        f"filas desde `2010-12-01` en `{SHEET_1}` son idénticas (como conjunto de registros) a las "
        f"del mismo rango en `{SHEET_2}` y se eliminaron de la primera hoja."
    )
    lines.append(
        f"- **Regla 5 (anulaciones):** se emparejaron **{fmt_int(matched_pairs)}** pares "
        f"anulación–venta ({fmt_int(rule_counts[4]['removed'])} filas eliminadas en total)."
    )
    lines.append(
        "- No se eliminaron otros duplicados exactos ni filas sin `Customer ID`."
    )
    lines.append("")

    lines.append("## 3. Códigos no estándar conservados")
    lines.append("")
    lines.append(
        "Códigos de `StockCode` presentes en `ventas_limpias.parquet` que no siguen el patrón "
        "estándar de 5 dígitos seguido opcionalmente de letras (`^\\d{5}[A-Z]*$`):"
    )
    lines.append("")
    total_non_std_rows = int(non_standard_kept["filas"].sum()) if not non_standard_kept.empty else 0
    lines.append(f"- Códigos distintos conservados: **{fmt_int(len(non_standard_kept))}**")
    lines.append(
        f"- Filas con estos códigos: **{fmt_int(total_non_std_rows)}** "
        f"({fmt_pct(total_non_std_rows, final_rows)} de las filas finales)"
    )
    lines.append("")
    if not non_standard_kept.empty:
        lines.append("| `StockCode` | Filas | Unidades | Descripción de ejemplo |")
        lines.append("| --- | ---: | ---: | --- |")
        for _, row in non_standard_kept.iterrows():
            desc = str(row["descripcion"]).replace("|", "\\|")
            lines.append(
                f"| `{row['StockCode']}` | {fmt_int(row['filas'])} | "
                f"{fmt_int(row['unidades'])} | {desc} |"
            )
        lines.append("")

    lines.append("## 4. Archivos generados")
    lines.append("")
    lines.append("| Archivo | Filas | Columnas | Detalle |")
    lines.append("| --- | ---: | ---: | --- |")
    lines.append(
        f"| `data/processed/ventas_limpias.parquet` | {fmt_int(stats['ventas']['filas'])} | 8 | "
        f"Transacciones limpias ({fmt_int(stats['ventas']['productos'])} productos) |"
    )
    lines.append(
        f"| `data/processed/demanda_diaria.parquet` | {fmt_int(stats['demanda']['filas'])} | 4 | "
        f"`fecha`, `stock_code`, `unidades`, `ingresos` ({fmt_int(stats['demanda']['dias'])} días, "
        f"{stats['demanda']['fecha_min']} a {stats['demanda']['fecha_max']}) |"
    )
    lines.append("")

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    sheets: dict[str, pd.DataFrame] = pd.read_excel(
        DATA_PATH,
        sheet_name=None,
        engine="openpyxl",
    )
    df1 = sheets[SHEET_1]
    df2 = sheets[SHEET_2]
    initial_rows = len(df1) + len(df2)

    rule_counts: list[dict] = []

    # Regla 1: Solapamiento
    before = initial_rows
    df, removed_1 = verify_and_remove_overlap(df1, df2)
    rule_counts.append(
        {
            "num": 1,
            "desc": "Solapamiento desde `2010-12-01` en `Year 2009-2010`",
            "before": before,
            "removed": removed_1,
            "after": len(df),
        }
    )

    # Regla 2: Normalización de StockCode
    before = len(df)
    df["StockCode"] = df["StockCode"].astype(str).str.strip().str.upper()
    rule_counts.append(
        {
            "num": 2,
            "desc": "Normalización de `StockCode` (texto, sin espacios, mayúsculas)",
            "before": before,
            "removed": 0,
            "after": len(df),
        }
    )

    # Regla 3: Eliminar Price <= 0
    before = len(df)
    df["Price"] = pd.to_numeric(df["Price"], errors="coerce")
    df = df.loc[df["Price"] > 0].copy()
    rule_counts.append(
        {
            "num": 3,
            "desc": "Eliminar filas con `Price <= 0`",
            "before": before,
            "removed": before - len(df),
            "after": len(df),
        }
    )

    # Regla 4: Eliminar códigos no-producto especificados
    before = len(df)
    is_excluded_code = df["StockCode"].isin(EXCLUDED_EXACT_CODES) | df["StockCode"].str.startswith(
        EXCLUDED_PREFIXES
    )
    df = df.loc[~is_excluded_code].copy()
    rule_counts.append(
        {
            "num": 4,
            "desc": "Eliminar códigos administrativos/no-producto especificados",
            "before": before,
            "removed": before - len(df),
            "after": len(df),
        }
    )

    # Regla 5: Emparejar y eliminar anulaciones con Customer ID
    before = len(df)
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
    df["Quantity"] = pd.to_numeric(df["Quantity"], errors="coerce")
    df, matched_pairs, removed_5 = match_cancellations(df)
    rule_counts.append(
        {
            "num": 5,
            "desc": f"Emparejar y eliminar anulaciones con `Customer ID` ({fmt_int(matched_pairs)} pares)",
            "before": before,
            "removed": removed_5,
            "after": len(df),
        }
    )

    # Regla 6: Eliminar filas restantes con Quantity <= 0
    before = len(df)
    df = df.loc[df["Quantity"] > 0].copy().reset_index(drop=True)
    rule_counts.append(
        {
            "num": 6,
            "desc": "Eliminar filas restantes con `Quantity <= 0`",
            "before": before,
            "removed": before - len(df),
            "after": len(df),
        }
    )

    # Códigos no estándar conservados
    is_non_standard = ~df["StockCode"].str.match(PRODUCT_CODE_PATTERN)
    non_std_df = df.loc[is_non_standard]
    if not non_std_df.empty:
        non_standard_kept = (
            non_std_df.groupby("StockCode", dropna=False)
            .agg(
                filas=("Quantity", "size"),
                unidades=("Quantity", "sum"),
                descripcion=(
                    "Description",
                    lambda s: str(s.dropna().iloc[0]).strip()
                    if not s.dropna().empty
                    else "(sin descripción)",
                ),
            )
            .sort_values(["filas", "StockCode"], ascending=[False, True])
            .reset_index()
        )
    else:
        non_standard_kept = pd.DataFrame(columns=["StockCode", "filas", "unidades", "descripcion"])

    # Exportar con DuckDB
    df_export = prepare_for_duckdb(df)
    stats = export_with_duckdb(df_export)

    # Escribir docs/limpieza.md
    write_report(
        initial_rows=initial_rows,
        rule_counts=rule_counts,
        final_rows=len(df_export),
        matched_pairs=matched_pairs,
        non_standard_kept=non_standard_kept,
        stats=stats,
    )

    print(f"Ventas limpias guardadas en: {VENTAS_PARQUET}")
    print(f"Demanda diaria guardada en: {DEMANDA_PARQUET}")
    print(f"Reporte generado en: {REPORT_PATH}")


if __name__ == "__main__":
    main()
