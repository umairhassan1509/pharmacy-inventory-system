import {
  Package,
  Layers,
  Clock3,
  TrendingDown,
} from "lucide-react";
import { Badge } from "./components/UI";
export default function Dashboard({ data, onNavigate, activePanel }) {
  if (!data) return <p className="loading">Loading your stock overview…</p>;
  const stats = [
    ["Medicines", data.medicine_count, Package, "blue"],
    ["Usable units", data.usable_units, Layers, "green"],
    ["Near-expiry batches", data.near_expiry_count, Clock3, "orange"],
    ["Low-stock medicines", data.low_stock_count, TrendingDown, "purple"],
  ];
  return (
    <>
      <section className="stats-grid">
        {stats.map(([name, value, Icon, color]) => (
          <article className="stat" key={name}>
            <span className={`stat-icon ${color}`}>
              <Icon size={20} />
            </span>
            <p>{name}</p>
            <strong>{value.toLocaleString()}</strong>
          </article>
        ))}
      </section>
      {activePanel && (
        <div className="dashboard-details" id="overview-details" key={activePanel}>
          <section className="panel" aria-labelledby="overview-details-title">
            <header className="panel-header">
              <h3 id="overview-details-title">{activePanel === "expiry" ? "Expiry watch" : "Low stock"}</h3>
              <button className="text-button"
                onClick={() => onNavigate(activePanel === "expiry" ? "batches" : "medicines")}>
                {activePanel === "expiry" ? "View batches" : "Review inventory"}
              </button>
            </header>
            {activePanel === "expiry" ? <ExpiryList alerts={data.alerts} /> : <LowStockList products={data.low_stock} />}
          </section>
        </div>
      )}
    </>
  );
}

function ExpiryList({ alerts }) {
  if (!alerts.length) return <p className="dashboard-empty">No batches need expiry review.</p>;
  return (
    <div className="dashboard-list" tabIndex={0} role="region" aria-label="Expiry alerts">
      {alerts.map((batch) => (
        <div className="alert-row" key={batch.id}>
          <span className={`medicine-dot ${batch.status === "expired" ? "red" : "amber"}`}>
            <Package size={18} aria-hidden="true" />
          </span>
          <div className="grow">
            <strong>{batch.medicine} <small>{batch.strength}</small></strong>
            <p>Batch {batch.number} · {batch.quantity} units · {batch.expiry_date}</p>
          </div>
          <Badge status={batch.status} />
        </div>
      ))}
    </div>
  );
}

function LowStockList({ products }) {
  if (!products.length) return <p className="dashboard-empty">No products are below their stock minimum.</p>;
  return (
    <div className="dashboard-list" tabIndex={0} role="region" aria-label="Low-stock products">
      {products.map((product) => (
        <div className="reorder-row" key={product.id}>
          <div>
            <strong>{product.name}</strong>
            <p>{product.usable_stock} available · Minimum {product.minimum_stock}</p>
          </div>
          <span className="reorder-number">+{product.reorder_quantity}<small>suggested</small></span>
        </div>
      ))}
    </div>
  );
}
