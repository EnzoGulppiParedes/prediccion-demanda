import { useEffect, useMemo, useRef, useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

function fmtPct(value, signed = false) {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "—";
  }
  const pct = value * 100;
  const formatted = pct.toLocaleString("es-ES", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  if (signed && pct > 0) {
    return `+${formatted}%`;
  }
  return `${formatted}%`;
}

function fmtUnits(value) {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "—";
  }
  return Number(value).toLocaleString("es-ES", {
    maximumFractionDigits: 1,
  });
}

function fmtAxisUnits(value) {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "";
  }
  const n = Number(value);
  if (Math.abs(n) >= 1000) {
    return `${(n / 1000).toLocaleString("es-ES", { maximumFractionDigits: 1 })}k`;
  }
  return n.toLocaleString("es-ES", { maximumFractionDigits: 0 });
}

function fmtShortDate(isoDate) {
  if (!isoDate) return "";
  const [year, month, day] = isoDate.split("-");
  if (!year || !month || !day) return isoDate;
  return `${day}-${month}-${year.slice(2)}`;
}

function CustomTooltip({ active, payload, label }) {
  if (!active || !payload || payload.length === 0) return null;
  const row = payload[0]?.payload;
  return (
    <div className="custom-tooltip">
      <div className="tooltip-date">Semana del {label}</div>
      {row?.periodo && <div className="tooltip-period">Periodo: {row.periodo}</div>}
      {payload.map((entry) => (
        <div className="tooltip-row" key={entry.dataKey}>
          <span style={{ color: entry.color }}>{entry.name}</span>
          <strong>{fmtUnits(entry.value)} u.</strong>
        </div>
      ))}
    </div>
  );
}

export default function App() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [selectedCode, setSelectedCode] = useState("");
  const [query, setQuery] = useState("");
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [viewMode, setViewMode] = useState("evaluacion");
  const selectorRef = useRef(null);

  useEffect(() => {
    let active = true;
    fetch("./datos/datos.json")
      .then((res) => {
        if (!res.ok) {
          throw new Error(`No se pudo cargar datos.json (HTTP ${res.status})`);
        }
        return res.json();
      })
      .then((json) => {
        if (!active) return;
        setData(json);
        if (json.productos && json.productos.length > 0) {
          const sortedByWape = [...json.productos].sort((a, b) => {
            const wa = a.metricas_prueba?.wape_modelo ?? Number.POSITIVE_INFINITY;
            const wb = b.metricas_prueba?.wape_modelo ?? Number.POSITIVE_INFINITY;
            return wa - wb;
          });
          const midIndex = Math.floor((sortedByWape.length - 1) / 2);
          const initial = sortedByWape[midIndex];
          setSelectedCode(initial.stock_code);
          setQuery(`${initial.stock_code} — ${initial.descripcion}`);
        }
      })
      .catch((err) => {
        if (!active) return;
        setError(err.message);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    function handleOutsideClick(event) {
      if (selectorRef.current && !selectorRef.current.contains(event.target)) {
        setDropdownOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutsideClick);
    return () => document.removeEventListener("mousedown", handleOutsideClick);
  }, []);

  const filteredProducts = useMemo(() => {
    if (!data?.productos) return [];
    const term = query.trim().toLowerCase();
    if (!term) return data.productos;
    const selected = data.productos.find((p) => p.stock_code === selectedCode);
    if (
      selected &&
      term === `${selected.stock_code} — ${selected.descripcion}`.toLowerCase()
    ) {
      return data.productos;
    }
    return data.productos.filter(
      (p) =>
        p.stock_code.toLowerCase().includes(term) ||
        p.descripcion.toLowerCase().includes(term)
    );
  }, [data, query, selectedCode]);

  const selectedProduct = useMemo(() => {
    if (!data?.productos) return null;
    return (
      data.productos.find((p) => p.stock_code === selectedCode) ||
      data.productos[0] ||
      null
    );
  }, [data, selectedCode]);

  const chartData = useMemo(() => {
    if (!selectedProduct) return [];
    if (viewMode === "evaluacion") {
      return selectedProduct.serie.filter(
        (pt) => pt.periodo === "validación" || pt.periodo === "prueba"
      );
    }
    return selectedProduct.serie;
  }, [selectedProduct, viewMode]);

  const modelWinsCount = useMemo(() => {
    if (!data?.productos) return 0;
    return data.productos.filter((p) => {
      const wm = p.metricas_prueba?.wape_modelo;
      const wr = p.metricas_prueba?.wape_referencia;
      return wm !== null && wr !== null && wm < wr;
    }).length;
  }, [data]);

  const { weeklyTotals, reliability } = useMemo(() => {
    if (!data?.productos) {
      return {
        weeklyTotals: [],
        reliability: { testWeeks: 0, winsWeeks: 0, underWeeks: 0 },
      };
    }

    const byWeek = new Map();
    for (const product of data.productos) {
      for (const pt of product.serie) {
        if (pt.periodo !== "validación" && pt.periodo !== "prueba") continue;
        let acc = byWeek.get(pt.semana);
        if (!acc) {
          acc = {
            semana: pt.semana,
            periodo: pt.periodo,
            real: 0,
            modelo: 0,
            referencia: 0,
            absErrModelo: 0,
            absErrReferencia: 0,
          };
          byWeek.set(pt.semana, acc);
        }
        const real = Number(pt.real ?? 0);
        const mod = Number(pt.modelo ?? 0);
        const ref = Number(pt.referencia ?? 0);
        acc.real += real;
        acc.modelo += mod;
        acc.referencia += ref;
        acc.absErrModelo += Math.abs(real - mod);
        acc.absErrReferencia += Math.abs(real - ref);
      }
    }

    const totals = Array.from(byWeek.values())
      .sort((a, b) => a.semana.localeCompare(b.semana))
      .map((w) => ({
        ...w,
        real: Math.round(w.real),
        modelo: Math.round(w.modelo * 100) / 100,
        referencia: Math.round(w.referencia * 100) / 100,
      }));

    const testOnly = totals.filter((w) => w.periodo === "prueba");
    const winsWeeks = testOnly.filter(
      (w) => w.absErrModelo < w.absErrReferencia
    ).length;
    const underWeeks = testOnly.filter((w) => w.modelo < w.real).length;

    return {
      weeklyTotals: totals,
      reliability: {
        testWeeks: testOnly.length,
        winsWeeks,
        underWeeks,
      },
    };
  }, [data]);

  if (error) {
    return (
      <main className="page">
        <div className="card status-box">Error al cargar los datos: {error}</div>
      </main>
    );
  }

  if (!data || !selectedProduct) {
    return (
      <main className="page">
        <div className="card status-box">Cargando datos de predicción…</div>
      </main>
    );
  }

  const { resumen } = data;
  const { prueba } = resumen;
  const valPeriod = resumen.periodos["validación"];
  const testPeriod = resumen.periodos["prueba"];
  const prodMetrics = selectedProduct.metricas_prueba;

  function handleSelectProduct(product) {
    setSelectedCode(product.stock_code);
    setQuery(`${product.stock_code} — ${product.descripcion}`);
    setDropdownOpen(false);
  }

  return (
    <main className="page">
      <header className="header">
        <h1>Predicción de demanda semanal</h1>
        <p className="subtitle">
          Pronóstico a una semana vista con LightGBM frente al promedio móvil de cuatro
          semanas para los {resumen.n_productos} productos con mayores ingresos de una tienda
          online británica.
        </p>
      </header>

      <section className="kpi-grid" aria-label="Métricas globales en periodo de prueba">
        <article className="card kpi-card">
          <span className="kpi-label">WAPE modelo</span>
          <span className="kpi-value accent">{fmtPct(prueba.wape_modelo)}</span>
          <span className="kpi-sub">LightGBM en prueba</span>
        </article>

        <article className="card kpi-card">
          <span className="kpi-label">WAPE referencia</span>
          <span className="kpi-value">{fmtPct(prueba.wape_referencia)}</span>
          <span className="kpi-sub">Promedio móvil en prueba</span>
        </article>

        <article className="card kpi-card">
          <span className="kpi-label">Sesgo modelo</span>
          <span className="kpi-value accent">{fmtPct(prueba.sesgo_modelo, true)}</span>
          <span className="kpi-sub">LightGBM en prueba</span>
        </article>

        <article className="card kpi-card">
          <span className="kpi-label">Sesgo referencia</span>
          <span className="kpi-value">{fmtPct(prueba.sesgo_referencia, true)}</span>
          <span className="kpi-sub">Promedio móvil en prueba</span>
        </article>
      </section>

      <div className="kpi-notes">
        <p className="kpi-wins">
          El modelo tiene menor error que la referencia en {modelWinsCount} de{" "}
          {resumen.n_productos} productos
        </p>
        <p className="kpi-glossary">
          WAPE: error total dividido por las ventas totales. Menor es mejor.
        </p>
        <p className="kpi-glossary">
          Sesgo: negativo significa que se predice menos de lo vendido.
        </p>
      </div>

      <section className="card panel" aria-labelledby="totales-titulo">
        <h2 id="totales-titulo" className="section-title">
          Ventas totales por semana ({resumen.n_productos} productos)
        </h2>

        <div className="period-legend">
          {valPeriod && (
            <span className="period-pill">
              <span className="swatch swatch-val" />
              Validación ({valPeriod.inicio} a {valPeriod.fin})
            </span>
          )}
          {testPeriod && (
            <span className="period-pill">
              <span className="swatch swatch-test" />
              Prueba ({testPeriod.inicio} a {testPeriod.fin})
            </span>
          )}
        </div>

        <div className="chart-box">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart
              data={weeklyTotals}
              margin={{ top: 12, right: 12, left: 0, bottom: 4 }}
            >
              <CartesianGrid stroke="rgba(148, 163, 184, 0.12)" strokeDasharray="3 3" />

              {valPeriod && (
                <ReferenceArea
                  x1={valPeriod.inicio}
                  x2={valPeriod.fin}
                  fill="#38bdf8"
                  fillOpacity={0.08}
                  ifOverflow="extendDomain"
                />
              )}
              {testPeriod && (
                <ReferenceArea
                  x1={testPeriod.inicio}
                  x2={testPeriod.fin}
                  fill="#f59e0b"
                  fillOpacity={0.09}
                  ifOverflow="extendDomain"
                />
              )}

              {testPeriod && (
                <ReferenceLine
                  x={testPeriod.inicio}
                  stroke="#f59e0b"
                  strokeOpacity={0.7}
                  strokeDasharray="4 4"
                />
              )}

              <XAxis
                dataKey="semana"
                tickFormatter={fmtShortDate}
                stroke="#a8b5c8"
                tick={{ fill: "#a8b5c8", fontSize: 11 }}
                minTickGap={32}
              />
              <YAxis
                tickFormatter={fmtAxisUnits}
                stroke="#a8b5c8"
                tick={{ fill: "#a8b5c8", fontSize: 11 }}
                width={46}
              />
              <Tooltip content={<CustomTooltip />} />
              <Legend
                wrapperStyle={{ fontSize: "12px", paddingTop: "8px", color: "#e2e8f0" }}
              />

              <Line
                type="linear"
                dataKey="real"
                name="Real"
                stroke="#e2e8f0"
                strokeWidth={2}
                dot={false}
                isAnimationActive={false}
              />
              <Line
                type="linear"
                dataKey="modelo"
                name="Modelo (LightGBM)"
                stroke="#38bdf8"
                strokeWidth={2.2}
                dot={false}
                isAnimationActive={false}
              />
              <Line
                type="linear"
                dataKey="referencia"
                name="Referencia (promedio móvil)"
                stroke="#f59e0b"
                strokeWidth={1.8}
                strokeDasharray="5 4"
                dot={false}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>

        <div className="reliability-box">
          <h3 className="subsection-title">¿Qué tan confiable es?</h3>
          <ul className="reliability-list">
            <li>
              El error equivale a <strong>{fmtPct(prueba.wape_modelo)}</strong> de lo vendido,
              producto por producto.
            </li>
            <li>
              Tiene menos error que el promedio simple en{" "}
              <strong>
                {reliability.winsWeeks} de {reliability.testWeeks}
              </strong>{" "}
              semanas.
            </li>
            <li>
              Predijo menos de lo vendido en{" "}
              <strong>
                {reliability.underWeeks} de {reliability.testWeeks}
              </strong>{" "}
              semanas.
            </li>
            <li>Sirve como orientación; no basta para decidir inventario por sí solo.</li>
          </ul>
        </div>
      </section>

      <section className="card panel" aria-label="Evolución semanal por producto">
        <div className="panel-controls">
          <div className="selector-wrap" ref={selectorRef}>
            <label htmlFor="product-search" className="field-label">
              Producto ({resumen.n_productos} disponibles)
            </label>
            <input
              id="product-search"
              type="text"
              className="search-input"
              value={query}
              placeholder="Buscar por código o descripción…"
              onFocus={() => setDropdownOpen(true)}
              onChange={(e) => {
                setQuery(e.target.value);
                setDropdownOpen(true);
              }}
              autoComplete="off"
            />
            {dropdownOpen && (
              <div className="dropdown" role="listbox" aria-label="Lista de productos">
                {filteredProducts.length === 0 ? (
                  <div className="dropdown-empty">No hay productos que coincidan.</div>
                ) : (
                  filteredProducts.map((product) => (
                    <button
                      type="button"
                      key={product.stock_code}
                      role="option"
                      aria-selected={product.stock_code === selectedCode}
                      className={`dropdown-item${
                        product.stock_code === selectedCode ? " active" : ""
                      }`}
                      onClick={() => handleSelectProduct(product)}
                    >
                      <span className="dropdown-code">{product.stock_code}</span>
                      <span className="dropdown-desc">{product.descripcion}</span>
                    </button>
                  ))
                )}
              </div>
            )}
          </div>

          <div className="range-toggle" role="group" aria-label="Rango del gráfico">
            <button
              type="button"
              className={`toggle-btn${viewMode === "completo" ? " active" : ""}`}
              onClick={() => setViewMode("completo")}
            >
              Serie completa
            </button>
            <button
              type="button"
              className={`toggle-btn${viewMode === "evaluacion" ? " active" : ""}`}
              onClick={() => setViewMode("evaluacion")}
            >
              Validación y prueba
            </button>
          </div>
        </div>

        <div className="product-summary">
          <div className="product-title">
            <span className="product-code-badge">{selectedProduct.stock_code}</span>
            <span className="product-name">{selectedProduct.descripcion}</span>
          </div>
          <div className="product-metrics">
            <span>
              WAPE modelo: <strong>{fmtPct(prodMetrics.wape_modelo)}</strong>
            </span>
            <span>
              WAPE ref.: <strong>{fmtPct(prodMetrics.wape_referencia)}</strong>
            </span>
            <span>
              Sesgo modelo: <strong>{fmtPct(prodMetrics.sesgo_modelo, true)}</strong>
            </span>
            <span>
              Sesgo ref.: <strong>{fmtPct(prodMetrics.sesgo_referencia, true)}</strong>
            </span>
          </div>
        </div>

        <div className="period-legend">
          {valPeriod && (
            <span className="period-pill">
              <span className="swatch swatch-val" />
              Validación ({valPeriod.inicio} a {valPeriod.fin})
            </span>
          )}
          {testPeriod && (
            <span className="period-pill">
              <span className="swatch swatch-test" />
              Prueba ({testPeriod.inicio} a {testPeriod.fin})
            </span>
          )}
        </div>

        <div className="chart-box">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart
              data={chartData}
              margin={{ top: 12, right: 12, left: 0, bottom: 4 }}
            >
              <CartesianGrid stroke="rgba(148, 163, 184, 0.12)" strokeDasharray="3 3" />

              {valPeriod && (
                <ReferenceArea
                  x1={valPeriod.inicio}
                  x2={valPeriod.fin}
                  fill="#38bdf8"
                  fillOpacity={0.08}
                  ifOverflow="extendDomain"
                />
              )}
              {testPeriod && (
                <ReferenceArea
                  x1={testPeriod.inicio}
                  x2={testPeriod.fin}
                  fill="#f59e0b"
                  fillOpacity={0.09}
                  ifOverflow="extendDomain"
                />
              )}

              {valPeriod && viewMode === "completo" && (
                <ReferenceLine
                  x={valPeriod.inicio}
                  stroke="#38bdf8"
                  strokeOpacity={0.6}
                  strokeDasharray="4 4"
                />
              )}
              {testPeriod && (
                <ReferenceLine
                  x={testPeriod.inicio}
                  stroke="#f59e0b"
                  strokeOpacity={0.7}
                  strokeDasharray="4 4"
                />
              )}

              <XAxis
                dataKey="semana"
                tickFormatter={fmtShortDate}
                stroke="#a8b5c8"
                tick={{ fill: "#a8b5c8", fontSize: 11 }}
                minTickGap={32}
              />
              <YAxis
                stroke="#a8b5c8"
                tick={{ fill: "#a8b5c8", fontSize: 11 }}
                width={46}
              />
              <Tooltip content={<CustomTooltip />} />
              <Legend
                wrapperStyle={{ fontSize: "12px", paddingTop: "8px", color: "#e2e8f0" }}
              />

              <Line
                type="linear"
                dataKey="real"
                name="Real"
                stroke="#e2e8f0"
                strokeWidth={2}
                dot={false}
                isAnimationActive={false}
              />
              <Line
                type="linear"
                dataKey="modelo"
                name="Modelo (LightGBM)"
                stroke="#38bdf8"
                strokeWidth={2.2}
                dot={false}
                connectNulls={false}
                isAnimationActive={false}
              />
              <Line
                type="linear"
                dataKey="referencia"
                name="Referencia (promedio móvil)"
                stroke="#f59e0b"
                strokeWidth={1.8}
                strokeDasharray="5 4"
                dot={false}
                connectNulls={false}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </section>

      <section className="card panel" aria-labelledby="como-se-hizo-titulo">
        <div className="section-header-row">
          <h2 id="como-se-hizo-titulo" className="section-title">
            Cómo se hizo
          </h2>
          <a
            className="code-link"
            href="https://github.com/EnzoGulppiParedes/prediccion-demanda"
            target="_blank"
            rel="noreferrer"
          >
            Ver código
          </a>
        </div>
        <ol className="steps-grid">
          <li className="step-item">
            <span className="step-label">1. Datos</span>
            <p className="step-desc">
              Registros transaccionales del conjunto Online Retail II (UCI).
            </p>
          </li>
          <li className="step-item">
            <span className="step-label">2. Limpieza</span>
            <p className="step-desc">
              Depuración de solapamientos, códigos administrativos y anulaciones con Python y
              DuckDB.
            </p>
          </li>
          <li className="step-item">
            <span className="step-label">3. Modelo</span>
            <p className="step-desc">
              LightGBM a una semana vista, comparado con un promedio móvil de cuatro semanas.
            </p>
          </li>
          <li className="step-item">
            <span className="step-label">4. Web</span>
            <p className="step-desc">
              Interfaz estática en React y Recharts alimentada desde un único archivo JSON.
            </p>
          </li>
        </ol>
      </section>

      <section className="card" aria-labelledby="limitaciones-titulo">
        <h2 id="limitaciones-titulo" className="section-title">
          Limitaciones
        </h2>
        <ul className="limitations-list">
          <li>
            <strong>El modelo subestima la demanda:</strong> en el periodo de prueba presenta un
            sesgo negativo de {fmtPct(prueba.sesgo_modelo, true)} (frente a{" "}
            {fmtPct(prueba.sesgo_referencia, true)} de la referencia), consecuencia esperada de
            optimizar error absoluto (mediana condicional) ante picos de pedidos mayoristas.
          </li>
          <li>
            <strong>Sin variables exógenas:</strong> solo utiliza ventas pasadas y calendario; no
            incorpora precios futuros, promociones, quiebres de stock ni días festivos.
          </li>
          <li>
            <strong>Historial anual limitado:</strong> el periodo disponible cubre un solo ciclo
            previo completo para la estacionalidad interanual.
          </li>
          <li>
            <strong>Cobertura acotada:</strong> los resultados aplican únicamente a los{" "}
            {resumen.n_productos} productos seleccionados con alta continuidad de ventas y no
            incluyen artículos nuevos ni demanda intermitente.
          </li>
        </ul>
      </section>

      <footer className="footer">
        <span>
          Fuente:{" "}
          <a
            href="https://archive.ics.uci.edu/dataset/502/online+retail+ii"
            target="_blank"
            rel="noreferrer"
          >
            Online Retail II (UCI)
          </a>
          , de Daqing Chen.
        </span>
        <span>
          Licencia:{" "}
          <a
            href="https://creativecommons.org/licenses/by/4.0/"
            target="_blank"
            rel="noreferrer"
          >
            CC BY 4.0
          </a>
          .
        </span>
      </footer>
    </main>
  );
}
