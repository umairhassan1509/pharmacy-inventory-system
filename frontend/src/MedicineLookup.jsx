import { useEffect, useState } from "react";
import { Search } from "lucide-react";
import { api } from "./api";
import { ErrorMessage, Field, Table } from "./components/UI";

const labels = {
  medicine: "Medicine name",
  generic: "Generic name",
  condition: "Disease name",
};
const formatCount = (count) => count.toLocaleString();

export default function MedicineLookup({ initialStock, revision, onAdd, onDetails }) {
  const [mode, setMode] = useState("medicine");
  const [query, setQuery] = useState("");
  const [stock, setStock] = useState(initialStock);
  const [page, setPage] = useState(1);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => {
      const params = new URLSearchParams({ mode, q: query.trim(), stock, page });
      api(`/medicine-list?${params}`)
        .then((data) => { if (active) { setResult(data); setError(""); } })
        .catch((failure) => { if (active) { setResult(null); setError(failure.message); } });
    }, query ? 180 : 0);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [mode, query, stock, page, revision]);

  function applyFilter(setValue, value) {
    setResult(null);
    setError("");
    setValue(value);
    setPage(1);
  }

  function changePage(nextPage) {
    setResult(null);
    setError("");
    setPage(nextPage);
  }

  const pageStart = result ? (result.page - 1) * result.page_size + 1 : 0;
  const pageEnd = result ? pageStart + result.medicines.length - 1 : 0;

  return (
    <section className="panel direct-medicines" aria-labelledby="all-medicines-title">
      <div className="medicine-filters">
        <Field label="Filter by">
          <select aria-label="Filter by" value={mode} onChange={(event) => applyFilter(setMode, event.target.value)}>
            {Object.entries(labels).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
          </select>
        </Field>
        <label className="field">
          <span>Filter medicines</span>
          <span className="medicine-search">
            <Search size={17} aria-hidden="true" />
            <input aria-label={labels[mode]} value={query} maxLength={160}
              placeholder={mode === "medicine" ? "Type a medicine name or barcode" : `Type a ${labels[mode].toLowerCase()}`}
              onChange={(event) => applyFilter(setQuery, event.target.value)} />
          </span>
        </label>
        <Field label="Stock status">
          <select aria-label="Stock status" value={stock} onChange={(event) => applyFilter(setStock, event.target.value)}>
            <option value="">All stock statuses</option>
            <option value="in">In stock</option>
            <option value="out">Out of stock</option>
            <option value="unrecorded">No stock recorded</option>
          </select>
        </Field>
      </div>
      <header className="panel-header medicine-list-heading">
        <h2 id="all-medicines-title">{query.trim() || stock ? "Matching medicines" : "All medicines"}</h2>
        {result && <span aria-live="polite" className="muted">{formatCount(result.total)} listings</span>}
      </header>
      <ErrorMessage error={error} />
      {!result && !error && <p className="loading" role="status">Loading medicines…</p>}
      {result && <>
        <Table columns={["Medicine / variant", "Generic name", "Usable units", "Stock status", "Action"]}
          rows={result.medicines} empty="No medicines match these filters."
          render={(row) => (
            <tr key={row.medicine_id ?? [row.reference.registration, row.name, row.reference.holder, row.reference.registered_on].join("/")}>
              <td>
                <strong>{row.name}</strong>
                {row.strength && <small>{row.strength}</small>}
                {row.alternatives?.length > 0 && <small>
                  Stock matches for pharmacist review: {row.alternatives.map((match) => match.name).join(", ")}
                </small>}
              </td>
              <td>{row.generic_name || "—"}</td>
              <td className="quantity-cell">{formatCount(row.usable_units)}</td>
              <td>
                <span className={`badge ${row.usable_units ? "normal" : ""}`}>
                  {row.usable_units ? "In stock" : row.medicine_id ? "Out of stock" : "No stock recorded"}
                </span>
              </td>
              <td>{row.medicine_id || !onAdd ? (
                <button className="text-button" type="button" aria-label={`View details for ${row.name}`}
                  onClick={() => onDetails(row)}>View details</button>
              ) : (
                <button className="text-button" type="button" aria-label={`Add stock for ${row.name}`}
                  onClick={() => onAdd(row.reference)}>Add stock</button>
              )}</td>
            </tr>
          )} />
        {mode === "condition" && query.trim() && <p className="form-help medicine-condition-note">
          Matches use recorded indications. Verify the product label before dispensing.
        </p>}
        {result.total > 0 && <div className="pagination medicine-pager">
          <span>Showing {formatCount(pageStart)}–{formatCount(pageEnd)} of {formatCount(result.total)} medicines</span>
          {result.pages > 1 && <div className="button-row">
            <button className="button outline" type="button" disabled={result.page <= 1}
              onClick={() => changePage(result.page - 1)}>Previous</button>
            <span>Page {formatCount(result.page)} of {formatCount(result.pages)}</span>
            <button className="button outline" type="button" disabled={result.page >= result.pages}
              onClick={() => changePage(result.page + 1)}>Next</button>
          </div>}
        </div>}
      </>}
    </section>
  );
}
