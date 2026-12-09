import { useEffect, useState } from "react";
import { api } from "./api";
import { ErrorMessage, Field, Table } from "./components/UI";

export default function MedicineRegistry({ onAdd }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    let active = true;
    const timer = setTimeout(() => {
      const params = new URLSearchParams({ q: query, page });
      api(`/medicine-registry?${params}`)
        .then((data) => { if (active) setResult(data); })
        .catch((failure) => { if (active) setError(failure.message); });
    }, query ? 180 : 0);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [open, query, page]);

  function search(value, nextPage) {
    setQuery(value);
    setPage(nextPage);
    setResult(null);
    setError("");
  }

  return (
    <details className="panel registry-panel" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>Pakistan medicine catalog</summary>
      {open && <>
        <p className="form-help">
          DRAP registration snapshot, April 2018 to June 2023. Check the current registration and the physical pack before stocking a product.
        </p>
        <div className="table-toolbar">
          <Field label="Search registered medicines" value={query} maxLength={160}
            placeholder="Brand, ingredient, holder, or registration number"
            onChange={(event) => search(event.target.value, 1)} />
          {result && <span className="result-count">{result.total.toLocaleString()} reference entries</span>}
        </div>
        <ErrorMessage error={error} />
        {!result && !error && <p className="form-help" role="status">Loading catalog…</p>}
        {result && <>
          <Table columns={["Registered product / variant", "Composition", "Registration holder", "DRAP registration", ...(onAdd ? [""] : [])]}
            rows={result.products} render={(product) => (
              <tr key={[product.registration, product.name, product.holder, product.registered_on].join("/")}>
                <td><strong>{product.name}</strong></td>
                <td>{product.composition || "—"}</td>
                <td>{product.holder || "—"}</td>
                <td>{product.registration}<small>{product.registered_on}</small></td>
                {onAdd && <td><button className="text-button" type="button"
                  aria-label={`Add ${product.name} to inventory`} onClick={() => onAdd(product)}>Add product</button></td>}
              </tr>
            )} />
          {result.pages > 1 && (
            <div className="pagination">
              <button className="button outline" disabled={result.page <= 1}
                onClick={() => search(query, result.page - 1)}>Previous</button>
              <span>Page {result.page} of {result.pages}</span>
              <button className="button outline" disabled={result.page >= result.pages}
                onClick={() => search(query, result.page + 1)}>Next</button>
            </div>
          )}
        </>}
      </>}
    </details>
  );
}
