import { useEffect, useRef, useState } from "react";
import { api, operationKey } from "./api";
import { productByBarcode } from "./barcodes";
import { ErrorMessage, Field } from "./components/UI";
import PrescriptionFields, { readPrescription } from "./PrescriptionFields";
import SalesReceipt from "./SalesReceipt";
import SaleBuyer, { priceForBuyer } from "./SaleBuyer";

function label(product) {
  return [product.brand, product.name, product.strength].filter(Boolean).join(" · ");
}

function currency(minor) {
  return `PKR ${minor / 100n}.${String(minor % 100n).padStart(2, "0")}`;
}

function eligibleBatches(batches, productId) {
  return batches.filter((batch) =>
    batch.medicine_id === productId && batch.quantity > 0 && batch.status !== "expired",
  );
}

function recentLabel(row) {
  return `#${row.number} · ${new Date(row.sold_at).toLocaleString()} · PKR ${row.total_pkr}`;
}

export default function Checkout({ medicines, batches, onSaved, onSingleSale }) {
  const [cart, setCart] = useState([]);
  const [buyer, setBuyer] = useState("customer");
  const [barcode, setBarcode] = useState("");
  const [productId, setProductId] = useState("");
  const [error, setError] = useState("");
  const [adds, setAdds] = useState(0);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState(null);
  const [invoice, setInvoice] = useState(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyPage, setHistoryPage] = useState(1);
  const [historyQuery, setHistoryQuery] = useState("");
  const [historyVersion, setHistoryVersion] = useState(0);
  const [history, setHistory] = useState(null);
  const [historyError, setHistoryError] = useState("");
  const [receiptLoading, setReceiptLoading] = useState(false);
  const scanner = useRef(null);

  useEffect(() => {
    scanner.current?.focus();
  }, []);

  useEffect(() => {
    if (!historyOpen) return;
    let active = true;
    setHistory(null);
    setHistoryError("");
    const timeout = window.setTimeout(() => {
      const params = new URLSearchParams({ page: historyPage, q: historyQuery });
      api(`/invoices?${params}`)
        .then((result) => { if (active) setHistory(result); })
        .catch((error) => { if (active) setHistoryError(error.message); });
    }, historyQuery ? 250 : 0);
    return () => {
      active = false;
      window.clearTimeout(timeout);
    };
  }, [historyOpen, historyPage, historyVersion, historyQuery]);

  async function addProduct(product) {
    if (!product || busy || pending) return;
    setError("");
    setAdds((count) => count + 1);
    try {
      const { batch, pricing, buyer_discounts } = await api(`/fefo/${product.id}`);
      if (!batch) throw new Error(`${product.name} has no eligible stock.`);
      if (pricing.unit_price_minor == null)
        throw new Error(`Ask the administrator to set a unit price for ${product.name} before billing.`);
      const id = operationKey();
      setCart((current) => {
        const existing = current.find((row) => row.batchId === batch.id);
        return existing
          ? current.map((row) => row === existing ? { ...row, quantity: String(Number(row.quantity) + 1), pricing, buyer_discounts } : row)
          : [...current, { id, product, batch, batchId: batch.id, quantity: "1", pricing, buyer_discounts }];
      });
    } catch (error) {
      setError(error.message);
    } finally {
      setAdds((count) => count - 1);
    }
  }

  function scan() {
    if (!barcode.trim() || busy || pending) return;
    const product = productByBarcode(medicines, barcode);
    setBarcode("");
    if (product) addProduct(product);
    else setError("Barcode is not registered. Add it to the product in Medicines first.");
    scanner.current?.focus();
  }

  function changeRow(id, change) {
    setCart((current) => current.map((row) => row.id === id ? { ...row, ...change } : row));
  }

  async function reloadPricing() {
    setError("");
    setBusy(true);
    try {
      const records = await Promise.all([...new Set(cart.map((row) => row.product.id))].map(async (id) => {
        const { pricing, buyer_discounts } = await api(`/fefo/${id}`);
        return [id, { pricing, buyer_discounts }];
      }));
      const quotes = new Map(records);
      setCart((current) => current.map((row) => ({ ...row, ...quotes.get(row.product.id) })));
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }

  async function submit(event) {
    event.preventDefault();
    if (busy || adds || !cart.length || hasMissingPrice) return;
    setError("");
    const values = new FormData(event.currentTarget);
    const payload = pending || {
      request_key: operationKey(),
      buyer_type: buyer,
      items: cart.map((row) => ({
        batch_id: row.batchId,
        quantity: Number(row.quantity),
        expected_pricing: priceForBuyer(row, buyer),
        ...(row.product.prescription_register && { prescription: readPrescription(values, row.id) }),
      })),
    };
    setBusy(true);
    try {
      const result = await api("/invoices", { method: "POST", body: payload });
      setPending(null);
      setCart([]);
      setBuyer("customer");
      setInvoice(result.invoice);
      setHistoryPage(1);
      setHistoryVersion((version) => version + 1);
      onSaved();
    } catch (error) {
      if (!error.status || error.status >= 500) {
        setPending(payload);
        setError("Sale status is unknown. Retry the same checkout to avoid recording it twice.");
      } else {
        setPending(null);
        setError(error.message);
      }
    } finally {
      setBusy(false);
    }
  }

  async function reprint(number) {
    setHistoryError("");
    setReceiptLoading(true);
    try {
      const result = await api(`/invoices/${number}`);
      setInvoice(result.invoice);
    } catch (error) {
      setHistoryError(error.message);
    } finally {
      setReceiptLoading(false);
    }
  }

  const totals = cart.reduce((sum, row) => {
    if (!/^[0-9]{1,9}$/.test(row.quantity) || row.pricing.unit_price_minor == null) return sum;
    const gross = BigInt(row.pricing.unit_price_minor) * BigInt(row.quantity);
    const discount = (gross * BigInt(row.buyer_discounts[buyer]) + 5000n) / 10000n;
    return { gross: sum.gross + gross, discount: sum.discount + discount };
  }, { gross: 0n, discount: 0n });
  const hasMissingPrice = cart.some((row) => row.pricing.unit_price_minor == null);
  const locked = busy || !!pending;

  return (
    <>
      <section className="panel checkout-panel">
        <h2>Checkout</h2>
        <form onSubmit={submit}>
          <fieldset className="checkout-fields" disabled={locked}>
            <SaleBuyer buyer={buyer} onChange={setBuyer} />
            <div className="checkout-picker">
              <label className="field">
                <span>Scan or enter product barcode</span>
                <input
                  ref={scanner}
                  value={barcode}
                  maxLength={64}
                  autoComplete="off"
                  onChange={(event) => setBarcode(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") {
                      event.preventDefault();
                      scan();
                    }
                  }}
                />
              </label>
              <button className="button outline" type="button" onClick={scan} disabled={!barcode.trim()}>Add barcode</button>
            </div>
            <div className="checkout-picker">
              <Field label="Product">
                <select value={productId} onChange={(event) => setProductId(event.target.value)}>
                  <option value="">Select a product</option>
                  {medicines.map((product) => <option key={product.id} value={product.id}>{label(product)}</option>)}
                </select>
              </Field>
              <button className="button outline" type="button" disabled={!productId}
                onClick={() => addProduct(medicines.find((product) => String(product.id) === productId))}>
                Add product
              </button>
            </div>
            {!cart.length && <p className="muted">The cart is empty.</p>}
            {cart.map((row) => {
              const available = eligibleBatches(batches, row.product.id);
              const selected = available.find((batch) => batch.id === row.batchId) || row.batch;
              const options = available.some((batch) => batch.id === row.batchId)
                ? available
                : [...available, selected];
              return (
                <div className="checkout-item" key={row.id}>
                  <div className="checkout-item-fields">
                    <div><strong>{label(row.product)}</strong><small>{row.pricing.unit_price_minor == null ? "Unit price missing" : currency(BigInt(row.pricing.unit_price_minor)) + " per unit"}</small></div>
                    <Field label="Batch">
                      <select value={row.batchId} onChange={(event) => {
                        const batch = available.find((batch) => String(batch.id) === event.target.value);
                        if (batch) changeRow(row.id, { batchId: batch.id, batch });
                      }}>
                        {options.map((batch) => (
                          <option key={batch.id} value={batch.id} disabled={cart.some((line) => line.id !== row.id && line.batchId === batch.id)}>
                            {batch.number} · {batch.quantity} available · {batch.expiry_date}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <Field label="Quantity" type="number" min="1" max={selected.quantity} required
                      value={row.quantity} onChange={(event) => changeRow(row.id, { quantity: event.target.value })} />
                    <button className="text-button" type="button" aria-label={`Remove ${row.product.name}`}
                      onClick={() => setCart((current) => current.filter((line) => line.id !== row.id))}>Remove</button>
                  </div>
                  {row.product.prescription_register && <PrescriptionFields prefix={row.id} label={`Prescription for ${row.product.name}`} />}
                </div>
              );
            })}
          </fieldset>
          {adds > 0 && <p role="status">Checking stock…</p>}
          {cart.length > 0 && !hasMissingPrice && (
            <dl className="checkout-totals">
              <div><dt>Subtotal</dt><dd>{currency(totals.gross)}</dd></div>
              <div><dt>Discount</dt><dd>{currency(totals.discount)}</dd></div>
              <div><dt><strong>Total</strong></dt><dd><strong>{currency(totals.gross - totals.discount)}</strong></dd></div>
            </dl>
          )}
          <ErrorMessage error={error} />
          <div className="button-row">
            <button className="button" type="submit" disabled={!cart.length || !!adds || busy || hasMissingPrice}>
              {busy ? "Working…" : pending ? "Retry checkout" : "Complete sale"}
            </button>
            <button className="button outline" type="button" disabled={!cart.length || !!adds || locked} onClick={reloadPricing}>Reload pricing</button>
            {cart.length === 0 && !adds && <button className="text-button" type="button" onClick={onSingleSale}>Record single-batch sale</button>}
          </div>
        </form>
      </section>
      <section className="panel checkout-panel">
        <details onToggle={(event) => setHistoryOpen(event.currentTarget.open)}>
          <summary>Saved receipts</summary>
          {historyOpen && (
            <Field label="Search saved receipts" placeholder="Receipt number or product name"
              value={historyQuery} maxLength={120} onChange={(event) => {
                setHistoryQuery(event.target.value);
                setHistoryPage(1);
              }} />
          )}
          <ErrorMessage error={historyError} />
          {historyOpen && !history && !historyError && <p role="status">Loading receipts…</p>}
          {history?.invoices.length === 0 && <p className="muted">{historyQuery.trim() ? "No matching receipts." : "No receipts recorded."}</p>}
          {history?.invoices.map((row) => (
            <button className="text-button receipt-link" key={row.number} type="button"
              disabled={receiptLoading} onClick={() => reprint(row.number)}>{recentLabel(row)}</button>
          ))}
          {history?.pages > 1 && (
            <div className="button-row">
              <button className="button outline" type="button" disabled={historyPage <= 1} onClick={() => setHistoryPage((page) => page - 1)}>Previous</button>
              <button className="button outline" type="button" disabled={historyPage >= history.pages} onClick={() => setHistoryPage((page) => page + 1)}>Next</button>
            </div>
          )}
        </details>
      </section>
      {invoice && <SalesReceipt invoice={invoice} onClose={() => { setInvoice(null); requestAnimationFrame(() => scanner.current?.focus()); }} />}
    </>
  );
}
