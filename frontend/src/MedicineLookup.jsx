import { useState } from "react";
import { api } from "./api";
import { ErrorMessage, Field, Table } from "./components/UI";

function StockMatches({ medicines }) {
  return (
    <Table
      columns={["Medicine", "Generic name", "Strength and formulation", "Usable stock"]}
      rows={medicines}
      render={(medicine) => (
        <tr key={medicine.id}>
          <td>{medicine.name}</td>
          <td>{medicine.generic_name || "—"}</td>
          <td>
            {[medicine.strength, medicine.dosage_form, medicine.route, medicine.release_type]
              .filter(Boolean)
              .join(" · ")}
          </td>
          <td>{medicine.usable_stock} units</td>
        </tr>
      )}
    />
  );
}

export default function MedicineLookup({ canFindAlternatives }) {
  const [mode, setMode] = useState(canFindAlternatives ? "medicine" : "condition");
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function search(event) {
    event.preventDefault();
    if (!query.trim()) return;
    setMatches(null);
    setError("");
    setBusy(true);
    try {
      const params = new URLSearchParams({ mode, q: query.trim() });
      const result = await api(`/medicines/lookup?${params}`);
      setMatches(result.medicines);
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }

  function changeMode(event) {
    setMode(event.target.value);
    setQuery("");
    setMatches(null);
    setError("");
  }

  const byCondition = mode === "condition";
  return (
    <section className="panel medicine-lookup" aria-labelledby="medicine-lookup-title">
      <h2 id="medicine-lookup-title">Medicine stock lookup</h2>
      <form className="lookup-form" onSubmit={search}>
        {canFindAlternatives && (
          <Field label="Search by">
            <select value={mode} onChange={changeMode} disabled={busy}>
              <option value="medicine">Medicine name</option>
              <option value="condition">Disease name</option>
            </select>
          </Field>
        )}
        <div className="lookup-query">
          <Field
            label={byCondition ? "Disease name" : "Medicine name"}
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setMatches(null);
              setError("");
            }}
            maxLength={byCondition ? 120 : 200}
            placeholder={byCondition ? "Enter the linked disease name" : "Enter the catalog name, with strength if needed"}
            required
            disabled={busy}
          />
        </div>
        <button className="button" type="submit" disabled={busy || !query.trim()}>
          {busy ? "Searching…" : "Search stock"}
        </button>
      </form>
      <ErrorMessage error={error} />
      {matches !== null && (
        <div className="lookup-results" aria-live="polite">
          {matches.length === 0 ? (
            <p>
              {byCondition
                ? "No usable stock linked to that disease name."
                : "No exact catalog entry found. Add the requested brand and its verified details to the catalog to look for matches."}
            </p>
          ) : byCondition ? (
            <>
              <p>In-stock medicines linked to {query.trim()}. Confirm suitability with a pharmacist.</p>
              <StockMatches medicines={matches} />
            </>
          ) : (
            matches.map((medicine) => (
              <article key={medicine.id}>
                <h3>{medicine.name} · {medicine.strength}</h3>
                <p>
                  {[
                    medicine.generic_name,
                    medicine.dosage_form,
                    medicine.route,
                    medicine.release_type,
                    medicine.usable_stock > 0
                      ? `${medicine.usable_stock} units in stock`
                      : "Out of usable stock",
                  ].filter(Boolean).join(" · ")}
                </p>
                {medicine.alternatives.length > 0 && (
                  <>
                    <p>Possible stock matches for pharmacist review before dispensing.</p>
                    <StockMatches medicines={medicine.alternatives} />
                  </>
                )}
                {medicine.usable_stock === 0 && medicine.alternatives.length === 0 && (
                  <p>No in-stock match with the same recorded formulation.</p>
                )}
              </article>
            ))
          )}
        </div>
      )}
    </section>
  );
}
