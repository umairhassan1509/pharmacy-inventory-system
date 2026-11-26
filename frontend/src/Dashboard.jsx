import {
  Package,
  Layers,
  Clock3,
  TrendingDown,
  Plus,
  ShoppingBag,
  CheckCircle2,
} from "lucide-react";
import { Badge, Empty } from "./components/UI";
export default function Dashboard({ data, user, onNavigate, onAction }) {
  if (!data) return <p className="loading">Loading your stock overview…</p>;
  const stats = [
    ["Medicines", data.medicine_count, Package, "blue"],
    ["Usable units", data.usable_units, Layers, "green"],
    ["Near-expiry batches", data.near_expiry_count, Clock3, "orange"],
    ["Low-stock medicines", data.low_stock_count, TrendingDown, "purple"],
  ];
  const canReceive = ["admin", "inventory"].includes(user.role),
    canSell = ["admin", "pharmacist"].includes(user.role);
  return (
    <>
      <section className="overview-hero">
        <div>
          <span className="eyebrow">YOUR DAILY OVERVIEW</span>
          <h2>
            Good care starts
            <br />
            with good stock.
          </h2>
          <p>Keep the essentials ready and every expiry in sight.</p>
          <div className="button-row">
            {canReceive && (
              <button className="button" onClick={() => onAction("receive")}>
                <Plus size={17} />
                Receive stock
              </button>
            )}
            {canSell && (
              <button
                className="button outline"
                onClick={() => onAction("sale")}
              >
                <ShoppingBag size={17} />
                Record sale
              </button>
            )}
          </div>
        </div>
        <div className="hero-stock-card">
          <span className="mini-icon">
            <CheckCircle2 size={22} />
          </span>
          <span>Recorded today</span>
          <strong>
            {data.sold_today}
            <small>units sold</small>
          </strong>
          <div className="stock-divider" />
          <span className="stock-foot">
            {data.expired_count} expired batches need review
          </span>
        </div>
      </section>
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
            <div>
              <h3>Expiry watch</h3>
              <p>Prioritize the batches that need attention.</p>
            </div>
            <button
              className="text-button"
              onClick={() => onNavigate("batches")}
            >
              View batches
            </button>
          </header>
          {data.alerts.length ? (
            data.alerts.map((b) => (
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
            ))
          ) : (
            <Empty text="All stocked batches are outside the expiry alert window." />
          )}
        </section>
        <section className="panel">
          <header className="panel-header">
            <div>
              <h3>Keep shelves ready</h3>
              <p>Usable stock at or below the minimum.</p>
            </div>
          </header>
          {data.low_stock.length ? (
            data.low_stock.map((m) => (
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
            ))
          ) : (
            <Empty text="Stock levels are above the configured minimums." />
          )}
          <button
            className="text-button panel-link"
            onClick={() => onNavigate("medicines")}
          >
            Review inventory
          </button>
        </section>
      </div>
    </>
  );
}
function PillIcon() {
  return <Package size={18} />;
}
