import { useEffect, useState } from "react";
import {
  Pill,
  LayoutDashboard,
  Package,
  Layers,
  ShoppingBag,
  History,
  ChartNoAxesCombined,
  Users,
  Settings,
  LogOut,
  Plus,
  Search,
  Menu,
  X,
  Download,
  Pencil,
  Bell,
} from "lucide-react";
import { api } from "./api";
import Auth from "./Auth";
import Dashboard from "./Dashboard";
import MedicineLookup from "./MedicineLookup";
import RecordForm from "./Forms";
import { Badge, Empty, ErrorMessage, Modal, Table } from "./components/UI";

const navigation = [
  ["dashboard", "Overview", LayoutDashboard],
  ["medicines", "Medicines", Package],
  ["batches", "Batches & expiry", Layers],
  ["sales", "Record sales", ShoppingBag],
  ["history", "Stock history", History],
  ["reports", "Reports", ChartNoAxesCombined],
  ["users", "Team access", Users],
];
const titles = {
  dashboard: "A little clarity, every day.",
  medicines: "Your medicine inventory.",
  batches: "Every batch, accounted for.",
  sales: "A sale with stock in sight.",
  history: "A record of every change.",
  reports: "See the whole picture.",
  users: "The people behind the care.",
};
export default function App() {
  const [user, setUser] = useState(null),
    [initial, setInitial] = useState(true),
    [page, setPage] = useState("dashboard");
  const [data, setData] = useState(null),
    [medicines, setMedicines] = useState([]),
    [batches, setBatches] = useState([]),
    [users, setUsers] = useState([]),
    [history, setHistory] = useState(null),
    [report, setReport] = useState([]);
  const [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [modal, setModal] = useState(null),
    [mobile, setMobile] = useState(false);
  const [query, setQuery] = useState(""),
    [status, setStatus] = useState(""),
    [stock, setStock] = useState(""),
    [kind, setKind] = useState("stock"),
    [historyPage, setHistoryPage] = useState(1),
    [dates, setDates] = useState({ from: "", to: "" });
  const [refresh, setRefresh] = useState(0),
    [loading, setLoading] = useState(false);
  useEffect(() => {
    api("/auth/session")
      .then((r) => setUser(r.user))
      .catch((e) => setError(e.message))
      .finally(() => setInitial(false));
    const expired = () => {
      setUser(null);
      setPage("dashboard");
    };
    window.addEventListener("session-expired", expired);
    return () => window.removeEventListener("session-expired", expired);
  }, []);
  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    Promise.all([api("/dashboard"), api("/medicines"), api("/batches")])
      .then(([d, m, b]) => {
        if (!cancelled) {
          setData(d);
          setMedicines(m.medicines);
          setBatches(b.batches);
        }
      })
      .catch((e) => {
        if (!cancelled) setError(e.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [user, refresh]);
  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    const request =
      page === "users"
        ? api("/users")
        : page === "history"
          ? api(`/movements?page=${historyPage}`)
          : page === "reports"
            ? api(`/reports?kind=${kind}&from=${dates.from}&to=${dates.to}`)
            : null;
    if (request)
      request
        .then((r) => {
          if (cancelled) return;
          if (page === "users") setUsers(r.users);
          if (page === "history") setHistory(r);
          if (page === "reports") setReport(r.rows);
        })
        .catch((e) => {
          if (!cancelled) setError(e.message);
        });
    return () => {
      cancelled = true;
    };
  }, [user, page, kind, dates, historyPage, refresh]);
  const canReceive = user && ["admin", "inventory"].includes(user.role),
    canSell = user && ["admin", "pharmacist"].includes(user.role),
    canReport = user && ["admin", "manager"].includes(user.role);
  function navigate(p) {
    setPage(p);
    setMobile(false);
    setQuery("");
    setNotice("");
    setError("");
  }
  async function logout() {
    try {
      await api("/auth/logout", { method: "POST" });
      setUser(null);
      setPage("dashboard");
    } catch (e) {
      setError(e.message);
    }
  }
  async function openSettings() {
    try {
      setModal({ type: "settings", record: await api("/settings") });
    } catch (e) {
      setError(e.message);
    }
  }
  function saved() {
    setModal(null);
    setRefresh((r) => r + 1);
    setNotice("Record saved successfully.");
  }
  if (initial)
    return <div className="startup">Opening Pharmacy Inventory…</div>;
  if (!user)
    return (
      <Auth
        sessionError={error}
        onLogin={(u) => {
          setUser(u);
          setError("");
        }}
      />
    );
  const filteredMedicines = medicines.filter((m) =>
    `${m.name} ${m.generic_name ?? ""} ${m.category} ${m.strength}`
      .toLowerCase()
      .includes(query.toLowerCase()),
  );
  const filteredBatches = batches.filter(
    (b) =>
      (!status || b.status === status) &&
      (!stock || (stock === "available" ? b.quantity > 0 : b.quantity === 0)) &&
      `${b.medicine} ${b.number}`.toLowerCase().includes(query.toLowerCase()),
  );
  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobile ? "open" : ""}`}>
        <a
          className="brand"
          href="/"
          onClick={(e) => {
            e.preventDefault();
            navigate("dashboard");
          }}
        >
          <span className="brand-mark">
            <Pill size={22} />
          </span>
          <span>
            Pharmacy<small>Inventory workspace</small>
          </span>
        </a>
        <button
          className="mobile-close icon-button"
          onClick={() => setMobile(false)}
          aria-label="Close navigation"
        >
          <X />
        </button>
        <div className="sidebar-label">WORKSPACE</div>
        <nav>
          {navigation
            .filter(([id]) => id !== "users" || user.role === "admin")
            .filter(([id]) => id !== "reports" || canReport)
            .filter(([id]) => id !== "sales" || canSell)
            .map(([id, label, Icon]) => (
              <button
                key={id}
                className={page === id ? "active" : ""}
                onClick={() => navigate(id)}
              >
                <Icon size={19} />
                {label}
                {id === "batches" && data?.expired_count > 0 && (
                  <span className="nav-count">{data.expired_count}</span>
                )}
              </button>
            ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="care-note">
            <span className="care-spark">✦</span>
            <strong>A step ahead of expiry.</strong>
            <p>Review your earliest-expiring batches before every sale.</p>
          </div>
          {user.role === "admin" && (
            <button onClick={openSettings}>
              <Settings size={18} />
              Workspace settings
            </button>
          )}
          <button onClick={logout}>
            <LogOut size={18} />
            Sign out
          </button>
          <div className="profile">
            <span className="avatar">
              {user.name.slice(0, 2).toUpperCase()}
            </span>
            <div>
              <strong>{user.name}</strong>
              <small>
                {user.role === "inventory" ? "Inventory staff" : user.role}
              </small>
            </div>
          </div>
        </div>
      </aside>
      {mobile && (
        <button
          className="sidebar-overlay"
          onClick={() => setMobile(false)}
          aria-label="Close navigation"
        />
      )}
      <div className="workspace">
        <header className="topbar">
          <button
            className="mobile-toggle icon-button"
            onClick={() => setMobile(true)}
            aria-label="Open navigation"
          >
            <Menu />
          </button>
          <span>
            Workspace{" "}
            <span className="breadcrumb">
              / {navigation.find((n) => n[0] === page)?.[1]}
            </span>
          </span>
          <div>
            <span className="today">
              {new Date().toLocaleDateString(undefined, {
                day: "numeric",
                month: "short",
                year: "numeric",
              })}
            </span>
            <button
              className="notification icon-button"
              onClick={() => {
                navigate("batches");
                setStatus("near_expiry");
              }}
              aria-label="View near-expiry batches"
            >
              <Bell size={20} />
              {data?.near_expiry_count > 0 && <i />}
            </button>
          </div>
        </header>
        <main className="main-content">
          <header className="page-heading">
            <div>
              <p className="eyebrow">PHARMACY INVENTORY</p>
              <h1>{titles[page]}</h1>
            </div>
            {page === "medicines" && canReceive && (
              <button
                className="button"
                onClick={() => setModal({ type: "medicine" })}
              >
                <Plus size={17} />
                Add medicine
              </button>
            )}
            {page === "batches" && canReceive && (
              <button
                className="button"
                onClick={() => setModal({ type: "receive" })}
              >
                <Plus size={17} />
                Receive stock
              </button>
            )}
            {page === "users" && (
              <button
                className="button"
                onClick={() => setModal({ type: "user" })}
              >
                <Plus size={17} />
                Add team member
              </button>
            )}
          </header>
          <ErrorMessage error={error} />
          {notice && (
            <div className="success" role="status">
              {notice}
              <button
                className="icon-button"
                onClick={() => setNotice("")}
                aria-label="Dismiss notification"
              >
                <X size={16} />
              </button>
            </div>
          )}
          {loading && (
            <p role="status" className="loading">
              Updating workspace…
            </p>
          )}
          {page === "dashboard" && (
            <Dashboard
              data={data}
              user={user}
              onNavigate={navigate}
              onAction={(type) => setModal({ type })}
            />
          )}
          {page === "medicines" && (
            <MedicineLookup key={refresh} canFindAlternatives={user.role === "admin"} />
          )}
          {["medicines", "batches"].includes(page) && (
            <section className="panel">
              <div className="table-toolbar">
                <label className="search">
                  <Search size={18} />
                  <input
                    aria-label="Search inventory"
                    placeholder={
                      page === "medicines"
                        ? "Search medicines…"
                        : "Search medicine or batch…"
                    }
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                  />
                </label>
                {page === "batches" && (
                  <>
                    <select
                      aria-label="Expiry status"
                      value={status}
                      onChange={(e) => setStatus(e.target.value)}
                    >
                      <option value="">All expiry statuses</option>
                      <option value="normal">Normal</option>
                      <option value="near_expiry">Near expiry</option>
                      <option value="expired">Expired</option>
                    </select>
                    <select
                      aria-label="Stock condition"
                      value={stock}
                      onChange={(e) => setStock(e.target.value)}
                    >
                      <option value="">All stock</option>
                      <option value="available">In stock</option>
                      <option value="empty">Empty</option>
                    </select>
                  </>
                )}
                <span className="result-count">
                  {page === "medicines"
                    ? filteredMedicines.length
                    : filteredBatches.length}{" "}
                  records
                </span>
              </div>
              {page === "medicines" ? (
                <Table
                  columns={[
                    "Medicine",
                    "Category",
                    "Usable stock",
                    "Minimum",
                    "Reorder suggestion",
                    ...(canReceive ? ["Action"] : []),
                  ]}
                  rows={filteredMedicines}
                  empty="Add your first medicine to begin tracking stock."
                  render={(m) => (
                    <tr key={m.id}>
                      <td>
                        <strong>{m.name}</strong>
                        <small>{m.strength}</small>
                      </td>
                      <td>{m.category}</td>
                      <td>
                        <span className={m.low_stock ? "stock-low" : ""}>
                          {m.usable_stock} units
                        </span>
                      </td>
                      <td>{m.minimum_stock}</td>
                      <td>{m.reorder_quantity} units</td>
                      {canReceive && (
                        <td>
                          <button
                            className="icon-button"
                            aria-label={`Edit ${m.name}`}
                            onClick={() =>
                              setModal({ type: "medicine", record: m })
                            }
                          >
                            <Pencil size={17} />
                          </button>
                        </td>
                      )}
                    </tr>
                  )}
                />
              ) : (
                <Table
                  columns={[
                    "Medicine / batch",
                    "Purchase date",
                    "Expiry date",
                    "Quantity",
                    "Status",
                    ...(canReceive ? ["Action"] : []),
                  ]}
                  rows={filteredBatches}
                  empty="No batches match these filters."
                  render={(b) => (
                    <tr key={b.id}>
                      <td>
                        <strong>
                          {b.medicine}{" "}
                          <span className="muted">{b.strength}</span>
                        </strong>
                        <small>{b.number}</small>
                      </td>
                      <td>{b.purchase_date}</td>
                      <td>{b.expiry_date}</td>
                      <td>{b.quantity}</td>
                      <td>
                        <Badge status={b.status} />
                      </td>
                      {canReceive && (
                        <td>
                          <button
                            className="text-button"
                            onClick={() =>
                              setModal({ type: "adjust", record: b })
                            }
                          >
                            Adjust
                          </button>
                        </td>
                      )}
                    </tr>
                  )}
                />
              )}
            </section>
          )}
          {page === "sales" && (
            <div className="sales-layout">
              <section className="panel form-panel">
                <h2>Record a sale</h2>
                <p className="muted">
                  Choose a medicine. FEFO suggests the earliest-expiring
                  eligible batch.
                </p>
                <RecordForm
                  key={refresh}
                  type="sale"
                  medicines={medicines}
                  batches={batches}
                  onSaved={() => {
                    setRefresh((r) => r + 1);
                    setNotice("Sale recorded and stock updated.");
                  }}
                  onClose={() => navigate("dashboard")}
                />
              </section>
              <aside className="sales-note">
                <ShoppingBag size={36} />
                <h2>Every unit counts.</h2>
                <p>
                  Expired and empty batches are excluded from selection. Stock
                  availability is checked again when you save.
                </p>
                <h3>Follow FEFO</h3>
                <p>
                  First Expiry, First Out helps your team prioritize eligible
                  batches approaching expiry.
                </p>
              </aside>
            </div>
          )}
          {page === "history" && (
            <section className="panel">
              <header className="panel-header">
                <div>
                  <h3>Stock movement history</h3>
                  <p>
                    Receipts, sales and adjustments with their staff record.
                  </p>
                </div>
              </header>
              <Table
                columns={[
                  "When",
                  "Medicine / batch",
                  "Movement",
                  "Change",
                  "Staff",
                  "Reason",
                ]}
                rows={history?.movements || []}
                render={(m) => (
                  <tr key={m.id}>
                    <td>{new Date(m.created_at + "Z").toLocaleString()}</td>
                    <td>
                      <strong>{m.medicine}</strong>
                      <small>{m.batch}</small>
                    </td>
                    <td>
                      <Badge status={m.kind} />
                    </td>
                    <td>
                      {m.quantity > 0 ? "+" : ""}
                      {m.quantity}
                    </td>
                    <td>{m.user}</td>
                    <td>{m.reason || "—"}</td>
                  </tr>
                )}
              />
              <div className="pagination">
                <button
                  className="button outline"
                  disabled={historyPage <= 1}
                  onClick={() => setHistoryPage((p) => p - 1)}
                >
                  Previous
                </button>
                <span>
                  Page {historyPage} of {history?.pages || 1}
                </span>
                <button
                  className="button outline"
                  disabled={historyPage >= (history?.pages || 1)}
                  onClick={() => setHistoryPage((p) => p + 1)}
                >
                  Next
                </button>
              </div>
            </section>
          )}
          {page === "reports" && (
            <section className="panel">
              <div className="table-toolbar">
                <select
                  aria-label="Report type"
                  value={kind}
                  onChange={(e) => setKind(e.target.value)}
                >
                  <option value="stock">Current stock</option>
                  <option value="expiry">Batch expiry</option>
                  <option value="sales">Sales</option>
                </select>
                {kind === "sales" && (
                  <>
                    <label className="date-filter">
                      From
                      <input
                        type="date"
                        value={dates.from}
                        onChange={(e) =>
                          setDates({ ...dates, from: e.target.value })
                        }
                      />
                    </label>
                    <label className="date-filter">
                      To
                      <input
                        type="date"
                        value={dates.to}
                        onChange={(e) =>
                          setDates({ ...dates, to: e.target.value })
                        }
                      />
                    </label>
                  </>
                )}
                <a
                  className="button outline export"
                  href={`/api/reports?kind=${kind}&format=csv&from=${dates.from}&to=${dates.to}`}
                >
                  <Download size={17} />
                  Export CSV
                </a>
              </div>
              {report.length ? (
                <Table
                  columns={Object.keys(report[0]).map((k) =>
                    k.replaceAll("_", " "),
                  )}
                  rows={report}
                  render={(r) => (
                    <tr key={r.id}>
                      {Object.entries(r).map(([k, v]) => (
                        <td key={k}>{String(v)}</td>
                      ))}
                    </tr>
                  )}
                />
              ) : (
                <Empty text="No report records for this selection." />
              )}
              <p className="report-footnote">
                Reorder guidance uses the last 30 days of sales and the
                configured planning window. Review suggestions against actual
                demand and supplier availability.
              </p>
            </section>
          )}
          {page === "users" && (
            <section className="panel">
              <Table
                columns={["Team member", "Email", "Role", "Status", "Action"]}
                rows={users}
                render={(u) => (
                  <tr key={u.id}>
                    <td>
                      <strong>{u.name}</strong>
                    </td>
                    <td>{u.email}</td>
                    <td>{u.role}</td>
                    <td>
                      <Badge status={u.active ? "Active" : "Disabled"} />
                    </td>
                    <td>
                      <button
                        className="text-button"
                        onClick={() => setModal({ type: "user", record: u })}
                      >
                        Manage access
                      </button>
                    </td>
                  </tr>
                )}
              />
            </section>
          )}
        </main>
        <footer className="workspace-footer">
          Pharmacy Inventory & Expiry Prevention System
          <span>Care in every detail.</span>
        </footer>
      </div>
      {modal && (
        <Modal
          title={
            {
              medicine: modal.record ? "Edit medicine" : "Add medicine",
              receive: "Receive stock",
              sale: "Record sale",
              adjust: "Adjust stock",
              user: modal.record ? "Manage team member" : "Add team member",
              settings: "Workspace settings",
            }[modal.type]
          }
          onClose={() => setModal(null)}
        >
          <RecordForm
            {...modal}
            canEditLookup={user.role === "admin"}
            medicines={medicines}
            batches={batches}
            onSaved={saved}
            onClose={() => setModal(null)}
          />
        </Modal>
      )}
    </div>
  );
}
