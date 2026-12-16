import { useEffect, useState } from "react";
import { api } from "./api";
import { ErrorMessage, Table } from "./components/UI";

export default function PrescriptionRegister() {
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);

  useEffect(() => {
    let active = true;
    setResult(null);
    setError("");
    api(`/prescription-register?page=${page}`)
      .then((value) => { if (active) setResult(value); })
      .catch((error) => { if (active) setError(error.message); });
    return () => { active = false; };
  }, [page]);

  return (
    <section className="panel" aria-label="Prescription sales register">
      <ErrorMessage error={error} />
      {!result && !error && <p className="catalog-add" role="status">Loading register…</p>}
      {result && (
        <>
          <Table
            columns={["Entry / sale date", "Patient and collector", "Prescription", "Product and stock", "Recorded by"]}
            rows={result.entries}
            empty="No prescription sales have been recorded."
            render={(entry) => (
              <tr key={entry.register_number}>
                <td><strong>#{entry.register_number}</strong><small>{new Date(entry.sold_at).toLocaleString("en-PK", {timeZone: "Asia/Karachi"})}</small></td>
                <td>
                  <strong>{entry.patient_name}</strong>
                  <small>{entry.patient_address}</small>
                  <small>Collected by {entry.collector_name}</small>
                  {entry.collector_address && <small>{entry.collector_address}</small>}
                  {entry.collector_phone && <small>{entry.collector_phone}</small>}
                </td>
                <td>
                  <strong>{entry.prescriber_name}</strong>
                  {entry.prescriber_registration && <small>{entry.prescriber_registration}</small>}
                  <small>{entry.prescription_reference} · {entry.prescription_date}</small>
                </td>
                <td>
                  <strong>{entry.medicine} · {entry.strength}</strong>
                  <small>{entry.manufacturer} · Batch {entry.batch_number} · Expiry {entry.expiry_date}</small>
                  <small>Received {entry.batch_quantity_received} · Sold {entry.quantity} · Balance {entry.batch_balance}</small>
                </td>
                <td>{entry.recorded_by}</td>
              </tr>
            )}
          />
          {result.pages > 1 && (
            <div className="pagination">
              <button className="button outline" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button>
              <span>Page {page} of {result.pages}</span>
              <button className="button outline" disabled={page >= result.pages} onClick={() => setPage(page + 1)}>Next</button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
