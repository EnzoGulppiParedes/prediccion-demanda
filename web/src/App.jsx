import { useEffect, useMemo, useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

const METHOD_ORDER = ["lightgbm", "lineal", "tweedie"];

const METHOD_SHORT_LABELS = {
  lightgbm: "LightGBM",
  lineal: "Lineal",
  tweedie: "Tweedie",
};

const TABS = [
  { id: "resumen", label: "Resumen" },
  { id: "productos", label: "Productos" },
  { id: "grupos", label: "Grupos" },
  { id: "modelos", label: "Modelos" },
  { id: "como", label: "Cómo se hizo" },
];

const MAX_PRODUCT_RESULTS_DESKTOP = 8;
const MAX_PRODUCT_RESULTS_MOBILE = 3;

function fmtPctShort(value) {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "—";
  }
  const pct = Math.abs(value) * 100;
  return `${pct.toLocaleString("es-ES", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })}%`;
}

function fmtShortOrLong(value) {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "—";
  }
  const pct = value * 100;
  const absFormatted = Math.abs(pct).toLocaleString("es-ES", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
  if (pct < 0) {
    return `${absFormatted}% corto`;
  }
  if (pct > 0) {
    return `${absFormatted}% largo`;
  }
  return `0,0%`;
}

function fmtBiasPhrase(value) {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "—";
  }
  if (value < 0) {
    return `se queda ${fmtPctShort(value)} corto`;
  }
  if (value > 0) {
    return `se pasa ${fmtPctShort(value)}`;
  }
  return "sin desvío";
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
    return `${(n / 1000).toLocaleString("es-ES", { maximumFractionDigits: 1 })} mil`;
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
      {payload.map((entry) => {
        const color =
          entry.dataKey === "real" || entry.color === "none" ? "#e2e8f0" : entry.color;
        return (
          <div className="tooltip-row" key={entry.dataKey}>
            <span style={{ color }}>{entry.name}</span>
            <strong>{fmtUnits(entry.value)} u.</strong>
          </div>
        );
      })}
    </div>
  );
}

function ChartLegend({ methodName }) {
  return (
    <div className="chart-legend" aria-label="Leyenda del gráfico">
      <span className="legend-item">
        <span className="legend-swatch-area" />
        Vendido
      </span>
      <span className="legend-item">
        <span className="legend-swatch-model" />
        {methodName}
      </span>
      <span className="legend-item">
        <span className="legend-swatch-ref" />
        Promedio simple
      </span>
    </div>
  );
}

export default function App() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [activeTab, setActiveTab] = useState("resumen");
  const [selectedMethod, setSelectedMethod] = useState("lightgbm");
  const [selectedCode, setSelectedCode] = useState("");
  const [query, setQuery] = useState("");
  const [viewMode, setViewMode] = useState("evaluacion");
  const [isMobile, setIsMobile] = useState(() =>
    typeof window !== "undefined" ? window.matchMedia("(max-width: 600px)").matches : false
  );

  useEffect(() => {
    const mq = window.matchMedia("(max-width: 600px)");
    const onChange = (e) => setIsMobile(e.matches);
    setIsMobile(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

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
          const sortedByError = [...json.productos].sort((a, b) => {
            const wa = a.metricas_prueba?.lightgbm?.wape ?? Number.POSITIVE_INFINITY;
            const wb = b.metricas_prueba?.lightgbm?.wape ?? Number.POSITIVE_INFINITY;
            return wa - wb;
          });
          const midIndex = Math.floor((sortedByError.length - 1) / 2);
          const initial = sortedByError[midIndex];
          setSelectedCode(initial.stock_code);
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

  const selectedProduct = useMemo(() => {
    if (!data?.productos) return null;
    return (
      data.productos.find((p) => p.stock_code === selectedCode) ||
      data.productos[0] ||
      null
    );
  }, [data, selectedCode]);

  const productResults = useMemo(() => {
    if (!data?.productos) return [];
    const maxResults = isMobile ? MAX_PRODUCT_RESULTS_MOBILE : MAX_PRODUCT_RESULTS_DESKTOP;
    const term = query.trim().toLowerCase();
    if (!term) {
      const top = data.productos.slice(0, maxResults);
      if (selectedProduct && !top.some((p) => p.stock_code === selectedProduct.stock_code)) {
        return [selectedProduct, ...top.slice(0, maxResults - 1)];
      }
      return top;
    }
    return data.productos
      .filter(
        (p) =>
          p.stock_code.toLowerCase().includes(term) ||
          p.descripcion.toLowerCase().includes(term)
      )
      .slice(0, maxResults);
  }, [data, query, selectedProduct, isMobile]);

  const chartData = useMemo(() => {
    if (!selectedProduct) return [];
    if (viewMode === "evaluacion") {
      return selectedProduct.serie.filter(
        (pt) => pt.periodo === "validación" || pt.periodo === "prueba"
      );
    }
    return selectedProduct.serie;
  }, [selectedProduct, viewMode]);

  const weeklyTotals = useMemo(() => {
    if (!data?.productos) return [];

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
          };
          byWeek.set(pt.semana, acc);
        }
        acc.real += Number(pt.real ?? 0);
        acc.modelo += Number(pt[selectedMethod] ?? 0);
        acc.referencia += Number(pt.referencia ?? 0);
      }
    }

    return Array.from(byWeek.values())
      .sort((a, b) => a.semana.localeCompare(b.semana))
      .map((w) => ({
        ...w,
        real: Math.round(w.real),
        modelo: Math.round(w.modelo * 100) / 100,
        referencia: Math.round(w.referencia * 100) / 100,
      }));
  }, [data, selectedMethod]);

  if (error) {
    return (
      <div className="shell">
        <main className="page">
          <div className="card status-box">Error al cargar los datos: {error}</div>
        </main>
      </div>
    );
  }

  if (!data || !selectedProduct) {
    return (
      <div className="shell">
        <main className="page">
          <div className="card status-box">Cargando datos de predicción…</div>
        </main>
      </div>
    );
  }

  const { resumen } = data;
  const { referencia, metodos } = resumen;
  const grupos = data.grupos || [];
  const activeMethod = metodos[selectedMethod] || metodos.lightgbm;
  const valPeriod = resumen.periodos["validación"];
  const testPeriod = resumen.periodos["prueba"];
  const prodMethodMetrics = selectedProduct.metricas_prueba[selectedMethod];
  const prodRefMetrics = selectedProduct.metricas_prueba.referencia;

  const compareRows = [
    { id: "referencia", nombre: "Promedio simple", wape: referencia.wape, sesgo: referencia.sesgo },
    ...METHOD_ORDER.map((key) => ({
      id: key,
      nombre: metodos[key].nombre,
      wape: metodos[key].wape,
      sesgo: metodos[key].sesgo,
    })),
  ];
  const maxErrorScale = Math.max(...compareRows.map((r) => Math.abs(r.wape || 0))) * 1.15 || 1;
  const maxBiasScale = Math.max(...compareRows.map((r) => Math.abs(r.sesgo || 0))) * 1.15 || 1;

  return (
    <div className="shell">
      <main className="page">
        <header className="header">
          <div className="eyebrow">
            Tienda online británica · {resumen.n_productos} productos principales
          </div>
          <h1>Anticipando la demanda semanal</h1>
          <p className="subtitle">
            ¿Se puede saber cuánto venderá una tienda la próxima semana? Se probaron tres
            modelos y se compararon con algo muy simple: promediar las últimas cuatro semanas.
          </p>
        </header>

        <div className="sticky-bar">
          <nav className="tabs-nav" aria-label="Secciones">
            {TABS.map((tab) => (
              <button
                type="button"
                key={tab.id}
                className={`bar-btn${activeTab === tab.id ? " active" : ""}`}
                onClick={() => setActiveTab(tab.id)}
                aria-pressed={activeTab === tab.id}
              >
                {tab.label}
              </button>
            ))}
          </nav>

          <div className="method-group" role="group" aria-label="Elegir método de predicción">
            {METHOD_ORDER.map((key) => {
              const m = metodos[key];
              if (!m) return null;
              return (
                <button
                  type="button"
                  key={key}
                  className={`bar-btn${selectedMethod === key ? " active" : ""}`}
                  onClick={() => setSelectedMethod(key)}
                  aria-pressed={selectedMethod === key}
                >
                  <span className="method-label-full">{m.nombre}</span>
                  <span className="method-label-short">
                    {METHOD_SHORT_LABELS[key] || m.nombre}
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        {activeTab === "resumen" && (
          <div className="tab-content">
            <section className="kpi-grid" aria-label="Resumen del método en prueba">
              <article className="card kpi-card">
                <div className="kpi-label">Error</div>
                <div className="kpi-value">{fmtPctShort(activeMethod.wape)}</div>
                <div className="kpi-note">
                  De lo vendido. El promedio simple tiene {fmtPctShort(referencia.wape)}. Menos
                  es mejor.
                </div>
              </article>

              <article className="card kpi-card">
                <div className="kpi-label">
                  {activeMethod.sesgo < 0 ? "Se queda corto" : "Se pasa"}
                </div>
                <div className="kpi-value">{fmtPctShort(activeMethod.sesgo)}</div>
                <div className="kpi-note">
                  En el total vendido. El promedio simple {fmtBiasPhrase(referencia.sesgo)}.
                </div>
              </article>

              <article className="card kpi-card">
                <div className="kpi-label">Gana al promedio simple</div>
                <div className="kpi-value">
                  {activeMethod.productos_ganados_ref} de {resumen.n_productos}
                </div>
                <div className="kpi-note">Productos donde se equivoca menos.</div>
              </article>
            </section>

            <section className="card panel" aria-labelledby="totales-titulo">
              <div className="chart-header">
                <h2 id="totales-titulo" className="section-title">
                  Ventas totales por semana ({resumen.n_productos} productos)
                </h2>
                <ChartLegend methodName={activeMethod.nombre} />
              </div>

              <div className="chart-box">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart
                    data={weeklyTotals}
                    margin={{ top: 22, right: 12, left: 0, bottom: 4 }}
                  >
                    <CartesianGrid vertical={false} stroke="#334566" strokeOpacity={0.55} />

                    {valPeriod && (
                      <ReferenceLine
                        x={valPeriod.inicio}
                        stroke="#7b8cab"
                        strokeWidth={1}
                        strokeDasharray="3 5"
                        label={{
                          value: isMobile ? "Val." : "Validación",
                          position: "insideTopLeft",
                          fill: "#a8b5c8",
                          fontSize: isMobile ? 10 : 11,
                          offset: 6,
                        }}
                      />
                    )}
                    {testPeriod && (
                      <ReferenceLine
                        x={testPeriod.inicio}
                        stroke="#7b8cab"
                        strokeWidth={1}
                        strokeDasharray="3 5"
                        label={{
                          value: "Prueba",
                          position: "insideTopLeft",
                          fill: "#a8b5c8",
                          fontSize: isMobile ? 10 : 11,
                          offset: 6,
                        }}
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
                      width={54}
                    />
                    <Tooltip content={<CustomTooltip />} />

                    <Area
                      type="linear"
                      dataKey="real"
                      name="Vendido"
                      fill="#4a5c7d"
                      fillOpacity={0.45}
                      stroke="none"
                      isAnimationActive={false}
                    />
                    <Line
                      type="linear"
                      dataKey="referencia"
                      name="Promedio simple"
                      stroke="#a8b5c8"
                      strokeWidth={1.5}
                      strokeDasharray="6 5"
                      dot={false}
                      isAnimationActive={false}
                    />
                    <Line
                      type="linear"
                      dataKey="modelo"
                      name={activeMethod.nombre}
                      stroke="#38bdf8"
                      strokeWidth={3.5}
                      dot={false}
                      isAnimationActive={false}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>

              <div className="reliability-box">
                <h3 className="subsection-title">¿Sirve?</h3>
                <p className="reliability-text">
                  A medias. Le gana al promedio, pero suele quedarse corto. No alcanza para
                  decidir cuánto stock comprar.
                </p>
                <p className="reliability-text">
                  En las {resumen.semanas_prueba} semanas de prueba, falló menos que el
                  promedio en {activeMethod.semanas_ganadas_ref} y se quedó corto en{" "}
                  {activeMethod.semanas_menor_vendido}.
                </p>
              </div>
            </section>
          </div>
        )}

        {activeTab === "productos" && (
          <div className="tab-content">
            <section className="product-search-section" aria-label="Buscar producto">
              <label htmlFor="product-search" className="field-label">
                Buscar producto ({resumen.n_productos} disponibles)
              </label>
              <input
                id="product-search"
                type="search"
                className="search-input"
                value={query}
                placeholder="Nombre o código"
                onChange={(e) => setQuery(e.target.value)}
                autoComplete="off"
              />

              <div className="product-pills" role="group" aria-label="Resultados de productos">
                {productResults.length === 0 ? (
                  <p className="empty-results">No hay productos que coincidan.</p>
                ) : (
                  productResults.map((product) => {
                    const isSelected = product.stock_code === selectedProduct.stock_code;
                    return (
                      <button
                        type="button"
                        key={product.stock_code}
                        className={`product-pill${isSelected ? " active" : ""}`}
                        onClick={() => setSelectedCode(product.stock_code)}
                        aria-pressed={isSelected}
                      >
                        <span className="pill-code">{product.stock_code}</span>
                        <span className="pill-name">{product.descripcion}</span>
                      </button>
                    );
                  })
                )}
              </div>

              <div className="product-stats-row">
                <span>
                  Error del modelo: <strong>{fmtPctShort(prodMethodMetrics?.wape)}</strong>
                </span>
                <span>
                  Promedio simple: <strong>{fmtPctShort(prodRefMetrics?.wape)}</strong>
                </span>
                <span>
                  Modelo: <strong>{fmtBiasPhrase(prodMethodMetrics?.sesgo)}</strong>
                </span>
              </div>
            </section>

            <section className="card panel" aria-label="Evolución semanal del producto">
              <div className="chart-header">
                <div className="product-chart-title">
                  <h2 className="section-title">{selectedProduct.descripcion}</h2>
                  <span className="product-code-badge">{selectedProduct.stock_code}</span>
                </div>
                <ChartLegend methodName={activeMethod.nombre} />
              </div>

              <div className="range-row">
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

              <div className="chart-box">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart
                    data={chartData}
                    margin={{ top: 22, right: 12, left: 0, bottom: 4 }}
                  >
                    <CartesianGrid vertical={false} stroke="#334566" strokeOpacity={0.55} />

                    {valPeriod && (
                      <ReferenceLine
                        x={valPeriod.inicio}
                        stroke="#7b8cab"
                        strokeWidth={1}
                        strokeDasharray="3 5"
                        label={{
                          value: isMobile ? "Val." : "Validación",
                          position: "insideTopLeft",
                          fill: "#a8b5c8",
                          fontSize: isMobile ? 10 : 11,
                          offset: 6,
                        }}
                      />
                    )}
                    {testPeriod && (
                      <ReferenceLine
                        x={testPeriod.inicio}
                        stroke="#7b8cab"
                        strokeWidth={1}
                        strokeDasharray="3 5"
                        label={{
                          value: "Prueba",
                          position: "insideTopLeft",
                          fill: "#a8b5c8",
                          fontSize: isMobile ? 10 : 11,
                          offset: 6,
                          dy: isMobile && viewMode === "completo" ? 14 : 0,
                        }}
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
                      width={54}
                    />
                    <Tooltip content={<CustomTooltip />} />

                    <Area
                      type="linear"
                      dataKey="real"
                      name="Vendido"
                      fill="#4a5c7d"
                      fillOpacity={0.45}
                      stroke="none"
                      isAnimationActive={false}
                    />
                    <Line
                      type="linear"
                      dataKey="referencia"
                      name="Promedio simple"
                      stroke="#a8b5c8"
                      strokeWidth={1.5}
                      strokeDasharray="6 5"
                      dot={false}
                      connectNulls={false}
                      isAnimationActive={false}
                    />
                    <Line
                      type="linear"
                      dataKey={selectedMethod}
                      name={activeMethod.nombre}
                      stroke="#38bdf8"
                      strokeWidth={3.5}
                      dot={false}
                      connectNulls={false}
                      isAnimationActive={false}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </section>
          </div>
        )}

        {activeTab === "grupos" && (
          <div className="tab-content">
            <p className="tab-intro">
              Algunos productos son más fáciles de predecir que otros. Aquí se separan según
              cómo se venden.
            </p>
            <section className="groups-grid" aria-label="Grupos de productos">
              {grupos.map((g) => (
                <article key={g.nombre} className="card group-card">
                  <h2 className="section-title">{g.nombre}</h2>
                  <p className="group-desc">
                    {g.cantidad} productos. {g.descripcion}
                  </p>
                  <div className="kpi-value">{fmtPctShort(g.wape_prueba[selectedMethod])}</div>
                  <div className="group-ref">
                    de error. Promedio simple: {fmtPctShort(g.wape_prueba.referencia)}
                  </div>
                  <div className="group-examples">Ejemplos: {g.ejemplos.join(" · ")}</div>
                </article>
              ))}
            </section>
          </div>
        )}

        {activeTab === "modelos" && (
          <div className="tab-content">
            <section className="bars-grid" aria-label="Comparación visual de métodos">
              <article className="card bar-card">
                <div className="bar-card-header">
                  <h2 className="section-title">Error</h2>
                  <div className="bar-card-note">Menos es mejor.</div>
                </div>
                <div className="bar-rows">
                  {compareRows.map((row) => {
                    const isSelected = row.id === selectedMethod;
                    const widthPct = `${Math.min(
                      100,
                      (Math.abs(row.wape || 0) / maxErrorScale) * 100
                    ).toFixed(1)}%`;
                    return (
                      <div className="bar-row" key={`err-${row.id}`}>
                        <div className="bar-row-meta">
                          <span>{row.nombre}</span>
                          <strong>{fmtPctShort(row.wape)}</strong>
                        </div>
                        <div className="bar-track">
                          <div
                            className={`bar-fill${isSelected ? " active" : ""}`}
                            style={{ width: widthPct }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </article>

              <article className="card bar-card">
                <div className="bar-card-header">
                  <h2 className="section-title">Cuánto se queda corto o largo</h2>
                  <div className="bar-card-note">
                    Sobre el total vendido. Más cerca de 0% es mejor.
                  </div>
                </div>
                <div className="bar-rows">
                  {compareRows.map((row) => {
                    const isSelected = row.id === selectedMethod;
                    const widthPct = `${Math.min(
                      100,
                      (Math.abs(row.sesgo || 0) / maxBiasScale) * 100
                    ).toFixed(1)}%`;
                    return (
                      <div className="bar-row" key={`bias-${row.id}`}>
                        <div className="bar-row-meta">
                          <span>{row.nombre}</span>
                          <strong>{fmtShortOrLong(row.sesgo)}</strong>
                        </div>
                        <div className="bar-track">
                          <div
                            className={`bar-fill${isSelected ? " active" : ""}`}
                            style={{ width: widthPct }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </article>
            </section>

            <section className="card panel" aria-labelledby="comparacion-titulo">
              <h2 id="comparacion-titulo" className="section-title">
                Comparación de métodos (prueba)
              </h2>
              <div className="table-scroll">
                <table className="comparison-table">
                  <thead>
                    <tr>
                      <th>Método</th>
                      <th className="num">Error</th>
                      <th className="num">Corto o largo</th>
                      <th className="num">Semanas &lt; vendido</th>
                      <th className="num">Semanas ganadas a ref.</th>
                      <th className="num">Productos ganados a ref.</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>{referencia.nombre}</td>
                      <td className="num">{fmtPctShort(referencia.wape)}</td>
                      <td className="num">{fmtShortOrLong(referencia.sesgo)}</td>
                      <td className="num">
                        {referencia.semanas_menor_vendido} de {resumen.semanas_prueba}
                      </td>
                      <td className="num">—</td>
                      <td className="num">—</td>
                    </tr>
                    {METHOD_ORDER.map((key) => {
                      const m = metodos[key];
                      if (!m) return null;
                      const isSelected = key === selectedMethod;
                      return (
                        <tr key={key} className={isSelected ? "row-active" : undefined}>
                          <td>{m.nombre}</td>
                          <td className="num">{fmtPctShort(m.wape)}</td>
                          <td className="num">{fmtShortOrLong(m.sesgo)}</td>
                          <td className="num">
                            {m.semanas_menor_vendido} de {resumen.semanas_prueba}
                          </td>
                          <td className="num">
                            {m.semanas_ganadas_ref} de {resumen.semanas_prueba}
                          </td>
                          <td className="num">
                            {m.productos_ganados_ref} de {resumen.n_productos}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <div className="comparison-cards" aria-label="Comparación de métodos en tarjetas">
                <article className="comparison-card">
                  <h3 className="comparison-card-title">{referencia.nombre}</h3>
                  <dl className="comparison-dl">
                    <div>
                      <dt>Error</dt>
                      <dd>{fmtPctShort(referencia.wape)}</dd>
                    </div>
                    <div>
                      <dt>Corto o largo</dt>
                      <dd>{fmtShortOrLong(referencia.sesgo)}</dd>
                    </div>
                    <div>
                      <dt>Semanas &lt; vendido</dt>
                      <dd>
                        {referencia.semanas_menor_vendido} de {resumen.semanas_prueba}
                      </dd>
                    </div>
                    <div>
                      <dt>Semanas ganadas a ref.</dt>
                      <dd>—</dd>
                    </div>
                    <div>
                      <dt>Productos ganados a ref.</dt>
                      <dd>—</dd>
                    </div>
                  </dl>
                </article>

                {METHOD_ORDER.map((key) => {
                  const m = metodos[key];
                  if (!m) return null;
                  const isSelected = key === selectedMethod;
                  return (
                    <article
                      key={key}
                      className={`comparison-card${isSelected ? " active" : ""}`}
                    >
                      <h3 className="comparison-card-title">{m.nombre}</h3>
                      <dl className="comparison-dl">
                        <div>
                          <dt>Error</dt>
                          <dd>{fmtPctShort(m.wape)}</dd>
                        </div>
                        <div>
                          <dt>Corto o largo</dt>
                          <dd>{fmtShortOrLong(m.sesgo)}</dd>
                        </div>
                        <div>
                          <dt>Semanas &lt; vendido</dt>
                          <dd>
                            {m.semanas_menor_vendido} de {resumen.semanas_prueba}
                          </dd>
                        </div>
                        <div>
                          <dt>Semanas ganadas a ref.</dt>
                          <dd>
                            {m.semanas_ganadas_ref} de {resumen.semanas_prueba}
                          </dd>
                        </div>
                        <div>
                          <dt>Productos ganados a ref.</dt>
                          <dd>
                            {m.productos_ganados_ref} de {resumen.n_productos}
                          </dd>
                        </div>
                      </dl>
                    </article>
                  );
                })}
              </div>

              <p className="comparison-note">
                No hay un ganador claro. LightGBM falla menos, pero se queda corto. La
                regresión lineal, que es mucho más simple, anda casi igual. Ella y Tweedie se
                probaron cuando ya se conocían los resultados de prueba.
              </p>
            </section>
          </div>
        )}

        {activeTab === "como" && (
          <div className="tab-content">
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
                    Se usaron ventas reales de una tienda británica, de 2009 a 2011.
                  </p>
                </li>
                <li className="step-item">
                  <span className="step-label">2. Limpieza</span>
                  <p className="step-desc">
                    Se sacaron duplicados, anulaciones y cargos que no eran productos.
                  </p>
                </li>
                <li className="step-item">
                  <span className="step-label">3. Modelos y grupos</span>
                  <p className="step-desc">
                    Se entrenaron tres modelos para predecir una semana hacia adelante. También
                    se agruparon los productos según cómo se venden.
                  </p>
                </li>
                <li className="step-item">
                  <span className="step-label">4. Web</span>
                  <p className="step-desc">
                    Se armó esta página para revisar los resultados.
                  </p>
                </li>
              </ol>
              <p className="metric-explainer">
                El error de la página es el WAPE: cuánto se equivocó en total, comparado con lo
                vendido.
              </p>
            </section>

            <section className="card" aria-labelledby="no-hace-titulo">
              <h2 id="no-hace-titulo" className="section-title">
                Lo que no hace
              </h2>
              <p className="limitations-text">
                No sabe de promociones, feriados ni quiebres de stock. Se basa en solo dos años
                de datos. Sirve para {resumen.n_productos} productos que se venden casi todas
                las semanas.
              </p>
            </section>
          </div>
        )}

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
    </div>
  );
}
