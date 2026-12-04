import {
  Package,
  Layers,
  Clock3,
  TrendingDown,
} from "lucide-react";
import { Badge } from "./components/UI";
export default function Dashboard({ data, onNavigate }) {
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
      <div className="dashboard-grid">
        <section className="panel">
          <header className="panel-header">
            <h3>Expiry watch</h3>
            <button
              className="text-button"
              onClick={() => onNavigate("batches")}
            >
              View batches
            </button>
          </header>
          {data.alerts.length ? (
            <div className="dashboard-list" tabIndex={0} role="region" aria-label="Expiry alerts">
              {data.alerts.map((b) => (
                <div className="alert-row" key={b.id}>
                  <span
                    className={`medicine-dot ${b.status === "expired" ? "red" : "amber"}`}
                  >
                    <PillIcon />
                  </span>
                  <div className="grow">
                    <strong>
                      {b.medicine} <small>{b.strength}</small>
                    </strong>
                    <p>
                      Batch {b.number} · {b.quantity} units · {b.expiry_date}
                    </p>
                  </div>
                  <Badge status={b.status} />
                </div>
              ))}
            </div>
          ) : (
            <p className="dashboard-empty">No batches need expiry review.</p>
          )}
        </section>
        <section className="panel">
          <header className="panel-header">
            <h3>Low stock</h3>
            <button
              className="text-button"
              onClick={() => onNavigate("medicines")}
            >
              Review inventory
            </button>
          </header>
          {data.low_stock.length ? (
            <div className="dashboard-list" tabIndex={0} role="region" aria-label="Low-stock products">
              {data.low_stock.map((m) => (
                <div className="reorder-row" key={m.id}>
                  <div>
                    <strong>{m.name}</strong>
                    <p>
                      {m.usable_stock} available · Minimum {m.minimum_stock}
                    </p>
                  </div>
                  <span className="reorder-number">
                    +{m.reorder_quantity}
                    <small>suggested</small>
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p className="dashboard-empty">No products are below their stock minimum.</p>
          )}
        </section>
      </div>
    </>
  );
}
function PillIcon() {
  return <Package size={18} />;
}
