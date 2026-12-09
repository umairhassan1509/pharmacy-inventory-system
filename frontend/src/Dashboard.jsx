import {
  Package,
  Layers,
  Clock3,
  TrendingDown,
  ArrowRight,
} from "lucide-react";
import { Badge } from "./components/UI";
export default function Dashboard({ data, onNavigate, activePanel }) {
  if (!data) return <p className="loading">Loading your stock overview…</p>;
  const stats = [
    ["Product families", data.medicine_count, Package, "blue"],
    ["Usable units", data.usable_units, Layers, "green"],
    ["Near-expiry batches", data.near_expiry_count, Clock3, "orange"],
    ["Low-stock families", data.low_stock_count, TrendingDown, "purple"],
  ];
  return (
    <>
      {typeof data.reference_medicines === "number" && (
        <div className="panel catalog-overview">
          <div><strong>{data.reference_medicines.toLocaleString()}</strong> medicines in the searchable catalog</div>
          <button className="text-button" type="button" onClick={() => onNavigate("medicines")}>Find medicines</button>
        </div>
      )}
      <section className="stats-grid">
        {stats.map(([name, value, Icon, color]) => (
          <article className="stat" key={name}>
            <span className={`stat-icon ${color}`}>
              <Icon size={20} />
            </span>
            <p>{name}</p>
            <strong>{value.toLocaleString()}</strong>
            {name === "Usable units" && value === 0 && <small>No unexpired stock recorded</small>}
          </article>
        ))}
      </section>
      {activePanel ? (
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
      ) : (
        <OverviewPanels data={data} onNavigate={onNavigate} />
      )}
    </>
  );
}

const pkr = new Intl.NumberFormat(undefined, { style: "currency", currency: "PKR" });
const chartDay = new Intl.DateTimeFormat(undefined, { weekday: "short" });
const chartDate = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short" });
const activityTime = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
const movementNames = { received: "Stock received", sold: "Sale recorded", adjusted: "Stock adjusted" };

function SalesOverview({ summary }) {
  const today = summary.days.at(-1);
  const maximum = Math.max(1, ...summary.days.map((day) => Number(day.net_pkr)));
  return (
    <section className="panel overview-panel" aria-labelledby="sales-overview-title">
      <header className="overview-panel-heading">
        <h2 id="sales-overview-title">Sales overview</h2>
        <span>Last 7 days</span>
      </header>
      <dl className="overview-sales-totals">
        <div><dt>Net sales today</dt><dd>{pkr.format(today.net_pkr)}</dd></div>
        <div><dt>Bills today</dt><dd>{summary.bills_today.toLocaleString()}</dd></div>
      </dl>
      <ul className="overview-chart" aria-label="Daily net sales over the last seven days">
        {summary.days.map((day) => {
          const date = new Date(day.date + "T12:00:00");
          const amount = Number(day.net_pkr);
          const description = `${chartDate.format(date)}: ${pkr.format(amount)}`;
          return (
            <li key={day.date} title={description} aria-label={description} className={day === today ? "current" : undefined}>
              <div className="overview-chart-track" aria-hidden="true">
                <span style={{ "--bar-height": `${100 * amount / maximum}%` }} />
              </div>
              <span aria-hidden="true">{chartDay.format(date)}</span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function OverviewPanels({ data, onNavigate }) {
  return (
    <div className={data.sales_summary ? "overview-panels with-sales" : "overview-panels"}>
      {data.sales_summary && <SalesOverview summary={data.sales_summary} />}
      <section className="panel overview-panel" aria-labelledby="stock-attention-title">
        <header className="overview-panel-heading">
          <h2 id="stock-attention-title">Needs attention</h2>
        </header>
        <div className="overview-attention">
          <button type="button" onClick={() => onNavigate("batches", { expiry: "expired", batchStock: "available" })}>
            <span>Expired batches</span>
            <strong>{data.expired_count.toLocaleString()}</strong>
            <ArrowRight size={16} aria-hidden="true" />
          </button>
          <button type="button" onClick={() => onNavigate("medicines", { productStock: "out" })}>
            <span>Families with out-of-stock variants</span>
            <strong>{data.out_of_stock_count.toLocaleString()}</strong>
            <ArrowRight size={16} aria-hidden="true" />
          </button>
        </div>
      </section>
      <section className="panel overview-panel overview-activity" aria-labelledby="activity-title">
        <header className="overview-panel-heading">
          <h2 id="activity-title">Recent activity</h2>
          <button className="text-button" type="button" onClick={() => onNavigate("history")}>
            View stock history
          </button>
        </header>
        {data.recent_activity.length ? (
          <ul className="overview-activity-list">
            {data.recent_activity.map((movement) => (
              <li key={movement.id}>
                <span>{movementNames[movement.kind] || movement.kind}</span>
                <strong title={[movement.brand, movement.medicine].filter(Boolean).join(" · ")}>
                  {[movement.brand, movement.medicine].filter(Boolean).join(" · ")}
                </strong>
                <span>{movement.quantity > 0 ? "+" : ""}{movement.quantity.toLocaleString()}</span>
                <time dateTime={movement.created_at}>{activityTime.format(new Date(movement.created_at))}</time>
              </li>
            ))}
          </ul>
        ) : <p className="dashboard-empty">No stock activity yet.</p>}
      </section>
    </div>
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
