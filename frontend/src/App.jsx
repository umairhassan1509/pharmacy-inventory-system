import { pharmacyDate } from "./quantities";
import { useEffect, useRef, useState } from "react";
import {
  LayoutDashboard,
  Package,
  Layers,
  ShoppingBag,
  History,
  ClipboardList,
  ChartNoAxesCombined,
  Users,
  Settings,
  LogOut,
  Plus,
  Search,
  Menu,
  X,
  Download,
  Bell,
  Clock3,
  TrendingDown,
} from "lucide-react";
import { api } from "./api";
import Auth from "./Auth";
import Dashboard from "./Dashboard";
import PrescriptionRegister from "./PrescriptionRegister";
import MedicineLookup from "./MedicineLookup";
import RecordForm from "./Forms";
import Checkout from "./Checkout";
import SalesReceipt from "./SalesReceipt";
import { Badge, Empty, ErrorMessage, Modal, Table } from "./components/UI";

const navigation = [
  ["dashboard", "Overview", LayoutDashboard],
  ["medicines", "Medicines", Package],
  ["batches", "Batches & expiry", Layers],
  ["sales", "Record sales", ShoppingBag],
  ["prescriptions", "Prescription register", ClipboardList],
  ["history", "Stock history", History],
  ["reports", "Reports", ChartNoAxesCombined],
  ["users", "Team access", Users],
];
export default function App() {
  const [user, setUser] = useState(null),
    [initial, setInitial] = useState(true),
    [page, setPage] = useState("dashboard");
  const pageHeading = useRef(null);
  const [overviewPanel, setOverviewPanel] = useState(null);
  const [splashReady, setSplashReady] = useState(false);
  const [data, setData] = useState(null),
    [medicines, setMedicines] = useState([]),
    [batches, setBatches] = useState([]),
    [users, setUsers] = useState([]),
    [history, setHistory] = useState(null),
    [report, setReport] = useState([]);
  const [formLocked, setFormLocked] = useState(false);
  const [reportState, setReportState] = useState(null);
  const [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [modal, setModal] = useState(null),
    [receiving, setReceiving] = useState(false),
    [receivingProduct, setReceivingProduct] = useState(null),
    [details, setDetails] = useState(null),
    [mobile, setMobile] = useState(false);
  const [query, setQuery] = useState(""),
    [status, setStatus] = useState(""),
    [stock, setStock] = useState(""),
    [catalogStock, setCatalogStock] = useState(""),
    [kind, setKind] = useState("stock"),
    [historyPage, setHistoryPage] = useState(1),
    [batchPage, setBatchPage] = useState(1),
    [dates, setDates] = useState({ from: "", to: "" });
  const reportKey = JSON.stringify([kind, dates.from, dates.to]);
  const [refresh, setRefresh] = useState(0),
    [receiptVersion, setReceiptVersion] = useState(0),
    [loading, setLoading] = useState(false);
  useEffect(() => {
    let today = pharmacyDate();
    const timer = setInterval(() => { const next = pharmacyDate(); if (next !== today) { today = next; setRefresh((r) => r + 1); } }, 15000);
    return () => clearInterval(timer);
  }, []);
  const [receiptVisible, setReceiptVisible] = useState(false);
  const [directReceipt, setDirectReceipt] = useState(null);
  function returnToSignIn() {
    setDirectReceipt(null);
    setReceiptVisible(false);
    setUser(null);
    setPage("dashboard");
    setOverviewPanel(null);
    setModal(null);
    setReceiving(false);
    setReceivingProduct(null);
    setDetails(null);
    setMobile(false);
    setNotice("");
    setError("");
    setData(null);
    setMedicines([]);
    setBatches([]);
  }
  useEffect(() => {
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const timer = window.setTimeout(() => setSplashReady(true), reduced ? 0 : 900);
    return () => window.clearTimeout(timer);
  }, []);
  useEffect(() => {
    api("/auth/session")
      .then((r) => setUser(r.user))
      .catch((e) => setError(e.message))
      .finally(() => setInitial(false));
    window.addEventListener("session-expired", returnToSignIn);
    return () => window.removeEventListener("session-expired", returnToSignIn);
  }, []);
  useEffect(() => {
    if (!user || receiptVisible) return;
    const controller = new AbortController();
    api("/dashboard?summary=1", { signal: controller.signal })
      .then(setData)
      .catch((e) => { if (e.name !== "AbortError") setError(e.message); });
    return () => controller.abort();
  }, [user, refresh, receiptVisible]);
  const needsBatches = page === "batches" || page === "sales" || modal?.type === "sale";
  const needsMedicines = needsBatches || Boolean(details?.medicine_id);
  useEffect(() => {
    if (!user || !needsMedicines || receiptVisible) {
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    const options = { signal: controller.signal };
    setLoading(true);
    Promise.all([api("/medicines", options), needsBatches ? api("/batches", options) : null])
      .then(([m, b]) => {
        if (controller.signal.aborted) return;
        setMedicines(m.medicines);
        if (b) setBatches(b.batches);
      })
      .catch((e) => { if (e.name !== "AbortError") setError(e.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [user, refresh, needsMedicines, needsBatches, receiptVisible]);
  useEffect(() => {
    if (!user || receiptVisible) return;
    let cancelled = false;
    if (page === "reports") { setReport([]); setReportState(null); }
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
          if (page === "reports") { setReport(r.rows); setReportState({ key: reportKey, ok: true }); }
        })
        .catch((e) => {
          if (!cancelled) {
            if (page === "reports") setReportState({ key: reportKey, error: e.message });
            else setError(e.message);
          }
        });
    return () => {
      cancelled = true;
    };
  }, [user, page, kind, dates, historyPage, refresh, receiptVisible]);
  const canReceive = user && ["admin", "inventory"].includes(user.role),
    canSell = user && ["admin", "pharmacist"].includes(user.role),
    canReport = user && ["admin", "manager"].includes(user.role);
  useEffect(() => {
    if (modal || receiving) pageHeading.current?.focus();
  }, [modal, receiving]);
  function navigate(p, { expiry = "", batchStock = "", productStock = "" } = {}) {
    if (formLocked) { setError("Resolve the pending sale before leaving this form."); return; }
    setDirectReceipt(null);
    setReceiptVisible(false);
    setPage(p);
    setModal(null);
    setOverviewPanel(null);
    setStatus(expiry);
    setStock(batchStock);
    setCatalogStock(productStock);
    setHistoryPage(1);
    setBatchPage(1);
    setReceiving(false);
    setReceivingProduct(null);
    setDetails(null);
    setMobile(false);
    setQuery("");
    setNotice("");
    setError("");
  }
  function openReceiving() {
    navigate("batches");
    setReceiving(true);
  }
  function receiveMedicine(id) {
    openReceiving();
    setReceivingProduct(id);
  }
  async function logout() {
    if (formLocked) { setError("Resolve the pending sale first."); return; }
    try {
      await api("/auth/logout", { method: "POST" });
      returnToSignIn();
    } catch (e) {
      setError(e.message);
    }
  }
  async function openSettings() {
    if (formLocked) { setError("Resolve the pending sale first."); return; }
    try {
      setModal({ type: "settings", record: await api("/settings") });
    } catch (e) {
      setError(e.message);
    }
  }
  function saved(result) {
    if (result.invoice) {
      setDirectReceipt(result.invoice);
      setReceiptVisible(true);
      closeForm();
    } else if (modal.type === "medicine" && modal.referenceProduct) {
      receiveMedicine(result.id);
      setNotice("Medicine added. Enter the batch details to receive stock.");
    } else {
      closeForm();
      setNotice("Record saved successfully.");
    }
    setRefresh((r) => r + 1);
  }
  if (initial || !splashReady)
    return (
      <div className="startup" role="status" aria-label="Opening Pharmacy Inventory">
        <img src="/pharmacy-logo.webp" alt="" width="128" height="128" />
        <span>Pharmacy Inventory</span>
      </div>
    );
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
  const pageTitle = navigation.find(([id]) => id === page)?.[1];
  const formTitle = modal && {
    medicine: modal.record ? "Edit product" : (modal.brand || modal.family) ? "Add variant" : "Add product",
    sale: modal.prescriptionOnly ? "Record prescription" : "Record sale",
    adjust: "Adjust stock",
    user: modal.record ? "Manage team member" : "Add team member",
    settings: "Settings",
  }[modal.type];
  function closeForm() {
    setFormLocked(false);
    setModal(null);
    requestAnimationFrame(() => pageHeading.current?.focus());
  }
  const prescriptionMedicines = medicines.filter((medicine) => medicine.prescription_register);
  const filteredBatches = batches.filter(
    (b) =>
      (!status || b.status === status) &&
      (!stock ||
        (stock === "available" && b.quantity > 0) ||
        (stock === "usable" && b.quantity > 0 && b.status !== "expired") ||
        (stock === "empty" && b.quantity === 0)) &&
      `${b.brand || ""} ${b.medicine} ${b.strength} ${b.number} ${b.medicine_id}`.toLowerCase().includes(query.toLowerCase()),
  );
  const batchPages = Math.max(1, Math.ceil(filteredBatches.length / 50));
  const visibleBatchPage = Math.min(batchPage, batchPages);
  const firstBatch = (visibleBatchPage - 1) * 50;
  const detailProduct = details && medicines.find((medicine) => medicine.id === details.medicine_id);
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
          <img className="brand-mark" src="/pharmacy-logo.webp" alt="" />
          <span>Pharmacy</span>
        </a>
        <button
          className="mobile-close icon-button"
          onClick={() => setMobile(false)}
          aria-label="Close navigation"
        >
          <X />
        </button>
        <nav>
          {navigation
            .filter(([id]) => id !== "users" || user.role === "admin")
            .filter(([id]) => id !== "reports" || canReport)
            .filter(([id]) => !["sales", "prescriptions"].includes(id) || canSell)
            .map(([id, label, Icon]) => (
              <button
                key={id}
                className={page === id && modal?.type !== "settings" ? "active" : ""}
                aria-current={page === id && modal?.type !== "settings" ? "page" : undefined}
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
          {user.role === "admin" && (
            <button onClick={openSettings} className={modal?.type === "settings" ? "active" : ""}
              aria-current={modal?.type === "settings" ? "page" : undefined}>
              <Settings size={18} />
              Settings
            </button>
          )}
          <button onClick={logout}>
            <LogOut size={18} />
            Sign out
          </button>
          <div className="profile" title={user.name}>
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
      <div className={page === "dashboard" && !modal ? "workspace overview-workspace" : "workspace"}>
        <header className="topbar">
          <button
            className="mobile-toggle icon-button"
            onClick={() => setMobile(true)}
            aria-label="Open navigation"
          >
            <Menu />
          </button>
          <h1 className="page-title" ref={pageHeading} tabIndex={-1}>
            {formTitle || (receiving ? "Receive stock" : pageTitle)}
          </h1>
          <div className="topbar-tools">
            {page === "dashboard" && !modal && (
              <div className="overview-actions" role="group" aria-label="Dashboard actions">
                {[
                  ["usable", "Usable stock", Layers],
                  ["expiry", "Expiry watch", Clock3],
                  ["stock", "Low stock", TrendingDown],
                ].map(([id, label, Icon]) => (
                  <button className="button outline" key={id} type="button" disabled={!data}
                    aria-expanded={overviewPanel === id}
                    aria-controls={overviewPanel === id ? "overview-details" : undefined}
                    onClick={() => {
                      const next = overviewPanel === id ? null : id;
                      setOverviewPanel(next);
                      if (next === "usable") setRefresh((revision) => revision + 1);
                    }}>
                    <Icon size={16} aria-hidden="true" /> {label}
                  </button>
                ))}
                {canReceive && (
                  <button className="button" onClick={openReceiving} disabled={!data}>
                    <Plus size={17} aria-hidden="true" /> Receive stock
                  </button>
                )}
                {canSell && (
                  <button className="button outline" onClick={() => navigate("sales")}>
                    <ShoppingBag size={17} aria-hidden="true" /> Record sale
                  </button>
                )}
              </div>
            )}
            {page === "medicines" && canReceive && !modal && (
              <button className="button" onClick={() => setModal({ type: "medicine" })}>
                <Plus size={17} /> Add medicine
              </button>
            )}
            {receiving && (
              <button className="button outline" onClick={() => navigate("batches")}>Back to batches</button>
            )}
            {page === "batches" && canReceive && !receiving && !modal && (
              <button className="button" onClick={openReceiving} disabled={!data}>
                <Plus size={17} /> Receive stock
              </button>
            )}
            {page === "prescriptions" && canSell && !modal && (
              <button className="button" disabled={!data}
                onClick={() => setModal({ type: "sale", prescriptionOnly: true })}>
                <Plus size={17} /> Record prescription
              </button>
            )}
            {page === "users" && !modal && (
              <button className="button" onClick={() => setModal({ type: "user" })}>
                <Plus size={17} /> Add team member
              </button>
            )}
            <span className="today">
              {new Date().toLocaleDateString(undefined, {
                timeZone: "Asia/Karachi",
                day: "numeric",
                month: "short",
                year: "numeric",
              })}
            </span>
            <button
              className="notification icon-button"
              onClick={() => navigate("batches", { expiry: "near_expiry", batchStock: "available" })}
              aria-label="View near-expiry batches"
            >
              <Bell size={20} />
              {data?.near_expiry_count > 0 && <i />}
            </button>
          </div>
        </header>
        <main
          className={page === "dashboard" && !modal ? "main-content overview-content" : "main-content"}
          aria-label={formTitle || pageTitle}
        >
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
          {directReceipt && <SalesReceipt invoice={directReceipt} onClose={() => {
            setDirectReceipt(null);
            setReceiptVisible(false);
          }} />}
          <div hidden={!!modal || !!directReceipt} className="page-content">
          {page === "dashboard" && (
            <Dashboard data={data} onNavigate={navigate} activePanel={overviewPanel} />
          )}
          {page === "medicines" && (
            <MedicineLookup
              key={catalogStock}
              initialStock={catalogStock}
              revision={refresh}
              onDetails={setDetails}
              onAdd={canReceive ? (product) => setModal({
                type: "medicine", category: "Medicine", referenceProduct: product,
              }) : undefined}
            />
          )}
          {page === "batches" && canReceive && receiving && (
            <section className="panel receiving-panel" aria-labelledby="receiving-title">
              <header className="panel-header"><h2 id="receiving-title">Receive stock</h2></header>
              {receivingProduct && !medicines.some((medicine) => medicine.id === receivingProduct) ? (
                <p className="loading" role="status">Loading medicine…</p>
              ) : <RecordForm
                key={receiptVersion}
                type="receive"
                initialMedicine={receivingProduct}
                medicines={medicines}
                batches={batches}
                onClose={() => setReceiving(false)}
                onSaved={() => {
                  setReceiptVersion((version) => version + 1);
                  setRefresh((version) => version + 1);
                  setNotice("Stock received.");
                }}
              />}
            </section>
          )}
          {page === "batches" && (
            <section className="panel">
              {receiving && <header className="panel-header batch-list-header"><h2>Existing batches</h2></header>}
              <div className="table-toolbar">
                <label className="search">
                  <Search size={18} />
                  <input aria-label="Search batches" placeholder="Search medicine or batch…"
                    value={query} onChange={(e) => { setQuery(e.target.value); setBatchPage(1); }} />
                </label>
                <select aria-label="Expiry status" value={status} onChange={(e) => { setStatus(e.target.value); setBatchPage(1); }}>
                  <option value="">All expiry statuses</option>
                  <option value="normal">Normal</option>
                  <option value="near_expiry">Near expiry</option>
                  <option value="expired">Expired</option>
                </select>
                <select aria-label="Stock condition" value={stock} onChange={(e) => { setStock(e.target.value); setBatchPage(1); }}>
                  <option value="">All stock</option>
                  <option value="available">In stock</option>
                  <option value="usable">Usable stock</option>
                  <option value="empty">Empty</option>
                </select>
                <span className="result-count">{filteredBatches.length.toLocaleString()} batches</span>
              </div>
              <Table
                columns={[
                  "Medicine / batch",
                  "Purchase date",
                  "Manufacturing date",
                  "Expiry date",
                  "Quantity",
                  "Status",
                  ...(canReceive ? ["Action"] : []),
                ]}
                rows={filteredBatches.slice(firstBatch, firstBatch + 50)}
                empty="No batches match these filters."
                render={(b) => (
                  <tr key={b.id}>
                    <td>
                      <strong>
                        {[b.brand, b.medicine].filter(Boolean).join(" · ")}{" "}
                        <span className="muted">{b.strength}</span>
                      </strong>
                      <small>{b.number} · Product #{b.medicine_id}</small>
                    </td>
                    <td>{b.purchase_date}</td>
                    <td>{b.manufacturing_date || "—"}</td>
                    <td>{b.expiry_date}</td>
                    <td>{b.quantity}</td>
                    <td>
                      <Badge status={b.status} />
                    </td>
                    {canReceive && (
                      <td>
                        <button
                          className="text-button"
                          disabled={b.quantity <= 0}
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
              {batchPages > 1 && <div className="pagination medicine-pager">
                <span>Showing {firstBatch + 1}–{Math.min(firstBatch + 50, filteredBatches.length)} of {filteredBatches.length.toLocaleString()} batches</span>
                <div className="button-row">
                  <button className="button outline" disabled={visibleBatchPage === 1}
                    onClick={() => setBatchPage(visibleBatchPage - 1)}>Previous</button>
                  <span>Page {visibleBatchPage} of {batchPages}</span>
                  <button className="button outline" disabled={visibleBatchPage === batchPages}
                    onClick={() => setBatchPage(visibleBatchPage + 1)}>Next</button>
                </div>
              </div>}
            </section>
          )}
          {page === "sales" && canSell && (
            <Checkout
              medicines={medicines}
              batches={batches}
              onSaved={() => setRefresh((value) => value + 1)}
              onReceiptVisibility={setReceiptVisible}
              onSingleSale={() => setModal({ type: "sale" })}
            />
          )}
          {page === "prescriptions" && canSell && <PrescriptionRegister key={refresh} />}
          {page === "history" && (
            <section className="panel">
              <header className="panel-header">
                <h3>Stock movement history</h3>
              </header>
              <Table
                columns={[
                  "When",
                  "Medicine / batch",
                  "Movement",
                  "Change",
                  "Staff",
                  "Tax category",
                  "Reason",
                ]}
                rows={history?.movements || []}
                render={(m) => (
                  <tr key={m.id}>
                    <td>{new Date(m.created_at).toLocaleString("en-PK", {timeZone: "Asia/Karachi"})}</td>
                    <td>
                      <strong>{[m.brand, m.medicine, m.strength].filter(Boolean).join(" · ")}</strong>
                      <small>{m.batch} · Product #{m.medicine_id}{m.identity_source === "legacy/current label" ? " · Legacy/current label" : ""}</small>
                    </td>
                    <td>
                      <Badge status={m.kind} />
                    </td>
                    <td>
                      {m.quantity > 0 ? "+" : ""}
                      {m.quantity}
                    </td>
                    <td>{m.user}</td>
                    <td>{m.tax_category || "—"}</td>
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
                  aria-disabled={!reportState?.ok || reportState.key !== reportKey}
                  onClick={(e) => { if (!reportState?.ok || reportState.key !== reportKey) e.preventDefault(); }}
                  href={reportState?.ok && reportState.key === reportKey ? `/api/reports?kind=${kind}&format=csv&from=${dates.from}&to=${dates.to}` : undefined}
                >
                  <Download size={17} />
                  Export CSV
                </a>
              </div>
              {reportState?.key !== reportKey ? <p role="status">Loading report…</p> : reportState.error ? <ErrorMessage error={reportState.error} /> : report.length ? (
                <Table
                  columns={Object.keys(report[0]).filter((key) => key !== "id").map((k) =>
                    k.replaceAll("_", " "),
                  )}
                  rows={report}
                  render={(r) => (
                    <tr key={r.id}>
                      {Object.entries(r).filter(([key]) => key !== "id").map(([k, v]) => (
                        <td key={k}>{v == null ? "—" : String(v)}</td>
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
              <header className="panel-header"><h2>Team members</h2></header>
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
          </div>
          {modal && (
            <section className="panel detail-page" aria-label={formTitle}>
              <RecordForm
                {...modal}
                canEditLookup={user.role === "admin"}
                medicines={modal.prescriptionOnly ? prescriptionMedicines : medicines}
                batches={batches}
                onSaved={saved}
                onLockChange={setFormLocked}
                onClose={closeForm}
              />
            </section>
          )}
        </main>
      </div>
      {details && <Modal title={details.name} onClose={() => setDetails(null)}>
        <div className="record-form medicine-details">
          <dl>
            <dt>Generic name</dt><dd>{details.generic_name || "—"}</dd>
            <dt>Strength or pack size</dt><dd>{details.strength || "—"}</dd>
            <dt>Usable units</dt><dd>{details.usable_units.toLocaleString()}</dd>
            {detailProduct && <>
              <dt>Barcode</dt><dd>{detailProduct.barcode || "—"}</dd>
              <dt>Sale Price 1</dt><dd>{detailProduct.unit_price ?? "—"}</dd>
              <dt>Sale Price 2</dt><dd>{detailProduct.wholesale_price ?? "—"}</dd>
            </>}
            {details.reference && <>
              <dt>DRAP registration</dt><dd>{details.reference.registration}</dd>
              <dt>Registration holder</dt><dd>{details.reference.holder}</dd>
            </>}
          </dl>
          {canReceive && detailProduct && (
            <div className="button-row">
              <button className="button outline" onClick={() => {
                setDetails(null);
                setModal({ type: "medicine", record: detailProduct });
              }}>Edit product</button>
              {(detailProduct.brand || detailProduct.family) && <button className="button outline" onClick={() => {
                const { brand, family, category } = detailProduct;
                setDetails(null);
                setModal({ type: "medicine", brand, family, category });
              }}>Add variant</button>}
              <button className="button" onClick={() => receiveMedicine(detailProduct.id)}>Receive stock</button>
            </div>
          )}
        </div>
      </Modal>}
    </div>
  );
}
