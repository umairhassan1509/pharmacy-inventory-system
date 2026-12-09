import { useEffect, useState } from "react";
import { api } from "./api";
import { ErrorMessage, Field, Table } from "./components/UI";

const labels = {
  medicine: "Medicine name",
  generic: "Generic name",
  condition: "Disease name",
};

function medicineName(medicine) {
  if (!medicine.brand || medicine.name.toLowerCase().startsWith(medicine.brand.toLowerCase()))
    return medicine.name;
  return `${medicine.brand} · ${medicine.name}`;
}

export default function MedicineLookup({ onAdd, onEdit }) {
  const [mode, setMode] = useState("medicine");
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [local, setLocal] = useState(null);
  const [catalog, setCatalog] = useState(null);
  const [localError, setLocalError] = useState("");
  const [catalogError, setCatalogError] = useState("");

  useEffect(() => {
    if (!query) return;
    let active = true;
    api(`/medicines/lookup?${new URLSearchParams({ mode, q: query })}`)
      .then((result) => { if (active) setLocal(result.medicines); })
      .catch((error) => { if (active) setLocalError(error.message); });
    return () => { active = false; };
  }, [mode, query]);

  useEffect(() => {
    let active = true;
    api(`/medicine-registry?${new URLSearchParams({ mode, q: query, page })}`)
      .then((result) => { if (active) setCatalog(result); })
      .catch((error) => { if (active) setCatalogError(error.message); });
    return () => { active = false; };
  }, [mode, query, page]);

  function apply(nextText, nextMode = mode) {
    const nextQuery = nextText.trim();
    if (nextQuery === query && nextMode === mode && page === 1) return;
    if (nextQuery !== query || nextMode !== mode) {
      setLocal(null);
      setLocalError("");
    }
    setCatalog(null);
    setCatalogError("");
    setPage(1);
    setMode(nextMode);
    setQuery(nextQuery);
  }

  function changePage(nextPage) {
    setCatalog(null);
    setCatalogError("");
    setPage(nextPage);
  }

  const localRows = (local ?? []).map((medicine) => ({ medicine, local: true }));
  const referenceRows = (catalog?.products ?? []).map((medicine) => ({ medicine, local: false }));
  const rows = [...(page === 1 ? localRows : []), ...referenceRows];

  return (
    <section className="panel medicine-lookup" aria-labelledby="medicine-lookup-title">
      <h2 id="medicine-lookup-title">Find medicines</h2>
      <form className="lookup-form" onSubmit={(event) => { event.preventDefault(); apply(text); }}>
        <Field label="Search by">
          <select value={mode} onChange={(event) => {
            setText("");
            apply("", event.target.value);
          }}>
            {Object.entries(labels).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
          </select>
        </Field>
        <div className="lookup-query">
          <Field label={labels[mode]} value={text} maxLength={160}
            placeholder={mode === "condition" ? "e.g. Fever" : mode === "generic" ? "e.g. Paracetamol" : "e.g. Panadol"}
            onChange={(event) => { setText(event.target.value); if (!event.target.value.trim()) apply(""); }} />
        </div>
        <button className="button" type="submit">Search</button>
      </form>
      <div className="lookup-results" aria-live="polite">
        <ErrorMessage error={localError} />
        <ErrorMessage error={catalogError} />
        {!catalog && !catalogError && <p role="status">Loading catalog…</p>}
        {query && local === null && !localError && <p role="status">Checking your stock…</p>}
        {catalog && <p className="form-help">
          {query && local !== null && <>{local.length.toLocaleString()} inventory matches · </>}
          {catalog.total.toLocaleString()} catalog matches
          {mode === "condition" && " · Matches use recorded indications. Check the product label before dispensing."}
        </p>}
        {(rows.length > 0 || catalog) && (
          <Table columns={["Medicine", "Generic name", "Usable stock", "Source", ...(onAdd || onEdit ? ["Action"] : [])]}
            rows={rows} empty="No medicines match this search."
            render={({ medicine, local }) => (
              <tr key={local ? `stock-${medicine.id}` : [medicine.registration, medicine.name, medicine.holder, medicine.registered_on].join("/")}>
                <td>
                  <strong>{medicineName(medicine)}</strong>
                  {(medicine.strength || medicine.holder) && <small>{medicine.strength || medicine.holder}</small>}
                  {medicine.alternatives?.length > 0 && (
                    <small>Stock matches for pharmacist review: {medicine.alternatives.map(medicineName).join(", ")}</small>
                  )}
                </td>
                <td>{medicine.generic_name || medicine.composition || "—"}</td>
                <td>{local ? `${medicine.usable_stock.toLocaleString()} units` : "—"}</td>
                <td>{local ? "Your inventory" : `DRAP ${medicine.registration}`}</td>
                {(onAdd || onEdit) && <td>
                  {local && onEdit && <button className="text-button" type="button"
                    aria-label={`Edit ${medicine.name}`} onClick={() => onEdit(medicine.id)}>Edit</button>}
                  {!local && onAdd && <button className="text-button" type="button"
                    aria-label={`Add ${medicine.name} to inventory`} onClick={() => onAdd(medicine)}>Add product</button>}
                </td>}
              </tr>
            )} />
        )}
        {catalog?.pages > 1 && <div className="pagination">
          <button className="button outline" type="button" disabled={catalog.page <= 1}
            onClick={() => changePage(catalog.page - 1)}>Previous</button>
          <span>Page {catalog.page} of {catalog.pages}</span>
          <button className="button outline" type="button" disabled={catalog.page >= catalog.pages}
            onClick={() => changePage(catalog.page + 1)}>Next</button>
        </div>}
      </div>
    </section>
  );
}
