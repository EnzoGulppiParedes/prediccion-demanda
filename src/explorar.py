from pathlib import Path
import re
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "raw" / "online_retail_II.xlsx"
OUTPUT_PATH = ROOT / "docs" / "exploracion.md"

PRODUCT_CODE_PATTERN = re.compile(r"^\d{5}[A-Za-z]*$")


def fmt_int(n: int) -> str:
    return f"{int(n):,}"


def fmt_pct(part: int, total: int) -> str:
    if total == 0:
        return "0.00%"
    return f"{(part / total) * 100:.2f}%"


def main() -> None:
    sheets: dict[str, pd.DataFrame] = pd.read_excel(
        DATA_PATH,
        sheet_name=None,
        engine="openpyxl",
    )

    sheet_names = list(sheets.keys())
    combined = pd.concat(sheets.values(), ignore_index=True)

    lines: list[str] = []
    lines.append("# Exploración inicial de `online_retail_II.xlsx`")
    lines.append("")
    lines.append(
        "Análisis exploratorio directo sobre el archivo original `data/raw/online_retail_II.xlsx`, "
        "sin modificar ni limpiar los datos."
    )
    lines.append("")

    # 1. Hojas, columnas, tipos y filas
    lines.append("## 1. Hojas, columnas, tipos y filas")
    lines.append("")
    lines.append("| Hoja | Filas | Columnas |")
    lines.append("| --- | ---: | ---: |")
    for name, df in sheets.items():
        lines.append(f"| {name} | {fmt_int(len(df))} | {len(df.columns)} |")
    lines.append(
        f"| **Total combinado** | **{fmt_int(len(combined))}** | **{len(combined.columns)}** |"
    )
    lines.append("")

    for name, df in sheets.items():
        lines.append(f"### Columnas y tipos en `{name}`")
        lines.append("")
        lines.append("| Columna | Tipo (`dtype`) |")
        lines.append("| --- | --- |")
        for col in df.columns:
            lines.append(f"| `{col}` | `{df[col].dtype}` |")
        lines.append("")

    # 2. Nulos por columna
    lines.append("## 2. Valores nulos por columna")
    lines.append("")
    for name, df in sheets.items():
        lines.append(f"### `{name}`")
        lines.append("")
        lines.append("| Columna | Nulos | Porcentaje |")
        lines.append("| --- | ---: | ---: |")
        for col in df.columns:
            nulls = int(df[col].isna().sum())
            lines.append(f"| `{col}` | {fmt_int(nulls)} | {fmt_pct(nulls, len(df))} |")
        lines.append("")

    lines.append("### Total combinado")
    lines.append("")
    lines.append("| Columna | Nulos | Porcentaje |")
    lines.append("| --- | ---: | ---: |")
    for col in combined.columns:
        nulls = int(combined[col].isna().sum())
        lines.append(f"| `{col}` | {fmt_int(nulls)} | {fmt_pct(nulls, len(combined))} |")
    lines.append("")

    # 3. Filas duplicadas exactas
    lines.append("## 3. Filas duplicadas exactas")
    lines.append("")
    lines.append("| Conjunto | Filas duplicadas exactas | Porcentaje |")
    lines.append("| --- | ---: | ---: |")
    for name, df in sheets.items():
        dups = int(df.duplicated().sum())
        lines.append(f"| {name} | {fmt_int(dups)} | {fmt_pct(dups, len(df))} |")
    total_dups = int(combined.duplicated().sum())
    lines.append(
        f"| **Total combinado** | **{fmt_int(total_dups)}** | **{fmt_pct(total_dups, len(combined))}** |"
    )
    lines.append("")

    # 4. Fecha mínima y máxima por hoja
    lines.append("## 4. Fecha mínima y máxima por hoja (`InvoiceDate`)")
    lines.append("")
    lines.append("| Hoja | Fecha mínima | Fecha máxima |")
    lines.append("| --- | --- | --- |")
    parsed_dates: dict[str, pd.Series] = {}
    for name, df in sheets.items():
        dt_series = pd.to_datetime(df["InvoiceDate"], errors="coerce")
        parsed_dates[name] = dt_series
        lines.append(f"| {name} | {dt_series.min()} | {dt_series.max()} |")
    combined_dt = pd.to_datetime(combined["InvoiceDate"], errors="coerce")
    lines.append(f"| **Total combinado** | **{combined_dt.min()}** | **{combined_dt.max()}** |")
    lines.append("")

    # 5. Fechas repetidas entre hojas
    lines.append("## 5. Fechas repetidas entre hojas")
    lines.append("")
    if len(sheet_names) >= 2:
        for i in range(len(sheet_names)):
            for j in range(i + 1, len(sheet_names)):
                s1, s2 = sheet_names[i], sheet_names[j]
                d1 = parsed_dates[s1].dropna()
                d2 = parsed_dates[s2].dropna()

                days1 = set(d1.dt.date)
                days2 = set(d2.dt.date)
                common_days = sorted(days1.intersection(days2))

                ts1 = set(d1)
                ts2 = set(d2)
                common_ts = sorted(ts1.intersection(ts2))

                rows_s1_days = int(d1.dt.date.isin(common_days).sum())
                rows_s2_days = int(d2.dt.date.isin(common_days).sum())

                lines.append(f"Comparación entre `{s1}` y `{s2}`:")
                lines.append("")
                lines.append(f"- Días calendario repetidos entre ambas hojas: **{fmt_int(len(common_days))}**")
                if common_days:
                    lines.append(f"- Rango de días repetidos: **{common_days[0]}** a **{common_days[-1]}**")
                    lines.append(f"- Filas en `{s1}` dentro de esos días: **{fmt_int(rows_s1_days)}**")
                    lines.append(f"- Filas en `{s2}` dentro de esos días: **{fmt_int(rows_s2_days)}**")
                lines.append(f"- Marcas de fecha y hora exactas repetidas entre ambas hojas: **{fmt_int(len(common_ts))}**")
                lines.append("")
    else:
        lines.append("El archivo contiene una sola hoja; no aplica comparación entre hojas.")
        lines.append("")

    # 6. Filas con cantidad <= 0 y con precio <= 0
    lines.append("## 6. Filas con `Quantity <= 0` y `Price <= 0`")
    lines.append("")
    lines.append("| Conjunto | `Quantity <= 0` | `Quantity < 0` | `Quantity == 0` | `Price <= 0` | `Price < 0` | `Price == 0` |")
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for name, df in list(sheets.items()) + [("Total combinado", combined)]:
        qty = pd.to_numeric(df["Quantity"], errors="coerce")
        price = pd.to_numeric(df["Price"], errors="coerce")
        q_le0 = int((qty <= 0).sum())
        q_lt0 = int((qty < 0).sum())
        q_eq0 = int((qty == 0).sum())
        p_le0 = int((price <= 0).sum())
        p_lt0 = int((price < 0).sum())
        p_eq0 = int((price == 0).sum())
        label = f"**{name}**" if name == "Total combinado" else name
        lines.append(
            f"| {label} | {fmt_int(q_le0)} ({fmt_pct(q_le0, len(df))}) | {fmt_int(q_lt0)} | {fmt_int(q_eq0)} | "
            f"{fmt_int(p_le0)} ({fmt_pct(p_le0, len(df))}) | {fmt_int(p_lt0)} | {fmt_int(p_eq0)} |"
        )
    lines.append("")

    # 7. Códigos que no parecen productos
    lines.append("## 7. Códigos (`StockCode`) que no parecen productos")
    lines.append("")
    lines.append(
        "Se consideran códigos atípicos aquellos valores de `StockCode` que no siguen el formato estándar "
        "de producto de 5 dígitos seguido opcionalmente de letras (`^\\d{5}[A-Za-z]*$`)."
    )
    lines.append("")
    stock_str = combined["StockCode"].astype(str).str.strip()
    is_non_product = ~stock_str.str.match(PRODUCT_CODE_PATTERN)
    non_prod_df = combined.loc[is_non_product].copy()
    non_prod_df["StockCode_str"] = stock_str.loc[is_non_product]

    non_prod_summary = (
        non_prod_df.groupby("StockCode_str", dropna=False)
        .agg(
            filas=("Quantity", "size"),
            unidades=("Quantity", "sum"),
            ejemplo_descripcion=(
                "Description",
                lambda s: str(s.dropna().iloc[0]).strip() if not s.dropna().empty else "(sin descripción)",
            ),
        )
        .sort_values("filas", ascending=False)
        .reset_index()
    )

    lines.append(f"- Códigos distintos detectados: **{fmt_int(len(non_prod_summary))}**")
    lines.append(
        f"- Total de filas con estos códigos: **{fmt_int(len(non_prod_df))}** "
        f"({fmt_pct(len(non_prod_df), len(combined))} del total)"
    )
    lines.append("")
    lines.append("| `StockCode` | Filas | Suma de `Quantity` | Descripción de ejemplo |")
    lines.append("| --- | ---: | ---: | --- |")
    for _, row in non_prod_summary.head(30).iterrows():
        desc = row["ejemplo_descripcion"].replace("|", "\\|")
        lines.append(
            f"| `{row['StockCode_str']}` | {fmt_int(row['filas'])} | {fmt_int(row['unidades'])} | {desc} |"
        )
    if len(non_prod_summary) > 30:
        lines.append("")
        lines.append(
            f"*Se muestran los 30 códigos más frecuentes de un total de {fmt_int(len(non_prod_summary))}.*"
        )
    lines.append("")

    # 8. 10 productos con más unidades vendidas
    lines.append("## 8. 10 productos con más unidades vendidas")
    lines.append("")
    lines.append(
        "Cálculo realizado sobre los datos originales sin filtrar, sumando `Quantity` por `StockCode` "
        "(se excluyen filas con `Quantity <= 0` en el ranking de unidades vendidas y se muestra también "
        "el neto total para referencia)."
    )
    lines.append("")

    work = combined.copy()
    work["StockCode_str"] = stock_str
    work["qty_pos"] = work["Quantity"].where(work["Quantity"] > 0, 0)

    top_products = (
        work.groupby("StockCode_str")
        .agg(
            unidades_vendidas=("qty_pos", "sum"),
            unidades_netas=("Quantity", "sum"),
            filas=("Quantity", "size"),
            descripcion=(
                "Description",
                lambda s: str(s.dropna().mode().iloc[0]).strip()
                if not s.dropna().empty
                else "(sin descripción)",
            ),
        )
        .sort_values("unidades_vendidas", ascending=False)
        .head(10)
        .reset_index()
    )

    lines.append("| # | `StockCode` | Descripción | Unidades vendidas (`Quantity > 0`) | Unidades netas | Filas |")
    lines.append("| ---: | --- | --- | ---: | ---: | ---: |")
    for idx, row in top_products.iterrows():
        desc = row["descripcion"].replace("|", "\\|")
        lines.append(
            f"| {idx + 1} | `{row['StockCode_str']}` | {desc} | "
            f"{fmt_int(row['unidades_vendidas'])} | {fmt_int(row['unidades_netas'])} | {fmt_int(row['filas'])} |"
        )
    lines.append("")

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"Reporte generado en: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
