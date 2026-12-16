import { saleUnits, invoiceSizeValid, MAX_INVOICE_LINES } from "./quantities";
import { useEffect, useRef, useState } from "react";
import { api, operationKey } from "./api";
import { productByBarcode } from "./barcodes";
import { ErrorMessage, Field, Table } from "./components/UI";
import PrescriptionFields, { readPrescription } from "./PrescriptionFields";
import SalesReceipt from "./SalesReceipt";
import SaleBuyer, { buyerLabels, priceForBuyer, priceTier, SaleTax, taxForAmount, taxLabels, selectedTaxRate, useSaleTax } from "./SaleBuyer";
import { Printer } from "lucide-react";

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

export default function Checkout({ medicines, batches, onSaved, onSingleSale, onReceiptVisibility }) {
  const [cart, setCart] = useState([]);
  const [buyer, setBuyer] = useState("customer");
  const [taxStatus, setTaxStatus] = useState("not_checked");
  const saleTax = useSaleTax();
  const [taxScheme, setTaxScheme] = useState("configured");

  const [barcode, setBarcode] = useState("");
  const [productId, setProductId] = useState("");
  const [error, setError] = useState("");
  const [adds, setAdds] = useState(0);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState(null);
  const taxRate = pending ? pending.expected_tax_bps : selectedTaxRate(saleTax, taxStatus, taxScheme);
  const [stockByProduct, setStockByProduct] = useState({});
  const cartRef = useRef(cart);
  cartRef.current = cart;
  const adding = useRef(false);
  const availableFor = (id) => stockByProduct[id] ?? eligibleBatches(batches, id);
  useEffect(() => { setStockByProduct({}); }, [batches]);
  const [invoice, setInvoice] = useState(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyPage, setHistoryPage] = useState(1);
  const [historyQuery, setHistoryQuery] = useState("");
  const [historyBuyer, setHistoryBuyer] = useState("");
  const [historyVersion, setHistoryVersion] = useState(0);
  const [history, setHistory] = useState(null);
  const [historyError, setHistoryError] = useState("");
  const [receiptLoading, setReceiptLoading] = useState(false);
  const scanner = useRef(null);

  useEffect(() => {
    if (!historyOpen && !invoice) scanner.current?.focus();
  }, [historyOpen, invoice]);

  useEffect(() => {
    if (!historyOpen) return;
    let active = true;
    setHistory(null);
    setHistoryError("");
    const timeout = window.setTimeout(() => {
      const params = new URLSearchParams({ page: historyPage, q: historyQuery, buyer_type: historyBuyer });
      api(`/invoices?${params}`)
        .then((result) => { if (active) setHistory(result); })
        .catch((error) => { if (active) setHistoryError(error.message); });
    }, historyQuery ? 250 : 0);
    return () => {
      active = false;
      window.clearTimeout(timeout);
    };
  }, [historyOpen, historyPage, historyVersion, historyQuery, historyBuyer]);

  async function addProduct(product) {
    if (!product || busy || pending) return;
    if (adding.current) { setError("Stock check in progress. Scan again when it finishes."); return; }
    adding.current = true;
    setError("");
    setAdds((count) => count + 1);
    try {
      const { batch, batches: fresh, buyer_pricing } = await api(`/fefo/${product.id}`);
      setStockByProduct((prev) => ({...prev, [product.id]: fresh}));
      if (!batch) throw new Error(`${product.name} has no eligible stock.`);
      const current = cartRef.current;
      const existing = current.find((row) => row.batchId === batch.id);
      if (existing && (saleUnits(existing.quantity) === null || saleUnits(existing.quantity) >= batch.quantity))
        throw new Error(`Batch ${batch.number} cannot supply another unit. Select another batch explicitly or reduce the quantity.`);
      if (!existing && current.length >= MAX_INVOICE_LINES)
        throw new Error("A receipt supports at most 100 lines. Complete this receipt before adding more.");
      const next = existing
        ? current.map((row) => row === existing ? { ...row, quantity: String(saleUnits(row.quantity) + 1), buyer_pricing, batch } : row)
        : [...current, { id: operationKey(), product, batch, batchId: batch.id, quantity: "1", buyer_pricing }];
      cartRef.current = next;
      setCart(next);
    } catch (error) {
      setError(error.message);
    } finally {
      adding.current = false;
      setAdds((count) => count - 1);
    }
  }

  const searchTerm = barcode.trim().toLowerCase();
  const matchingProducts = searchTerm ? medicines.filter((product) =>
    label(product).toLowerCase().includes(searchTerm),
  ) : medicines;

  function scan() {
    if (!searchTerm || busy || pending) return;
    const product = productByBarcode(medicines, barcode) ||
      (matchingProducts.length === 1 && !/^\d+$/.test(searchTerm) ? matchingProducts[0] : null);
    if (product) {
      setBarcode("");
      addProduct(product);
    } else if (matchingProducts.length) {
      setError("Choose the exact variant in the Product list.");
    } else {
      setBarcode("");
      setError("No matching product or barcode. Check the label or search in Medicines.");
    }
    scanner.current?.focus();
  }

  function changeRow(id, change) {
    setCart((current) => current.map((row) => row.id === id ? { ...row, ...change } : row));
  }

  async function reloadPricing(message = "") {
    setError(message);
    setBusy(true);
    saleTax.reload();
    try {
      const records = await Promise.all([...new Set(cart.map((row) => row.product.id))].map(async (id) => {
        const { buyer_pricing, batches } = await api(`/fefo/${id}`);
        return [id, { buyer_pricing, batches }];
      }));
      const quotes = new Map(records);
      setStockByProduct(Object.fromEntries(records.map(([id, quote]) => [id, quote.batches])));
      setCart((current) => current.map((row) => ({ ...row, buyer_pricing: quotes.get(row.product.id).buyer_pricing })));
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }

  async function submit(event) {
    event.preventDefault();
    if (busy || adds || !cart.length || (!pending && (hasMissingPrice || missingTaxRate || invalidQuantity))) return;
    setError("");
    const values = new FormData(event.currentTarget);
    const payload = pending || {
      request_key: operationKey(),
      buyer_type: buyer,
      tax_status: taxStatus,
      expected_tax_bps: taxRate,
      ...(taxScheme !== "configured" && { tax_scheme: taxScheme }),
      items: cart.map((row) => ({
        batch_id: row.batchId,
        quantity: saleUnits(row.quantity),
        expected_pricing: priceForBuyer(row, buyer),
        ...(row.product.prescription_register && { prescription: readPrescription(values, row.id) }),
      })),
    };
    if (!invoiceSizeValid(payload)) { setError("Receipt exceeds 100 lines or 64 KiB. Split the receipt or shorten prescription details."); return; }
    setBusy(true);
    try {
      const result = await api("/invoices", { method: "POST", body: payload, signal: AbortSignal.timeout(20000) });
      setPending(null);
      setCart([]);
      setBuyer("customer");
      setTaxStatus("not_checked");
      setTaxScheme("configured");
      onReceiptVisibility(true);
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
        if (error.status === 409) await reloadPricing(error.message + " Stock and pricing refreshed; review your cart.");
        else setError(error.message);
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
      onReceiptVisibility(true);
      setInvoice(result.invoice);
    } catch (error) {
      setHistoryError(error.message);
    } finally {
      setReceiptLoading(false);
    }
  }

  if (invoice) {
    return <SalesReceipt invoice={invoice} onClose={() => {
      setInvoice(null);
      onReceiptVisibility(false);
    }} />;
  }

  const invalidQuantity = !pending && cart.some((row) => {
    const units = saleUnits(row.quantity);
    const batch = availableFor(row.product.id).find((b) => b.id === row.batchId);
    return units === null || !batch || units > batch.quantity;
  });
  const subtotal = cart.reduce((sum, row) => {
    const price = priceForBuyer(row, buyer).unit_price_minor;
    return saleUnits(row.quantity) === null || price == null
      ? sum : sum + BigInt(price) * BigInt(row.quantity);
  }, 0n);
  const tax = taxForAmount(subtotal, taxRate);
  const hasMissingPrice = cart.some((row) => priceForBuyer(row, buyer).unit_price_minor == null);
  const missingTaxRate = taxStatus !== "not_checked" && taxRate == null;
  const locked = busy || !!pending;

  return (
    <>
      <div className="checkout-toolbar" hidden={!!invoice}>
        <h2>{historyOpen ? "Saved receipts" : "Checkout"}</h2>
        <button className="button outline" type="button" disabled={locked || !!adds}
          onClick={() => setHistoryOpen((open) => !open)}>
          {historyOpen ? "Back to checkout" : "Saved receipts"}
        </button>
      </div>
      <form className="checkout-layout" onSubmit={submit} hidden={historyOpen || !!invoice}>
        <div>
          <fieldset className="checkout-fields" disabled={locked}>
            <section className="panel checkout-panel">
              <div className="form-grid">
                <SaleBuyer buyer={buyer} onChange={(value) => { setBuyer(value); setTaxScheme("configured"); }} />
                <SaleTax status={taxStatus} onChange={setTaxStatus} tax={saleTax} buyer={buyer} scheme={taxScheme} onScheme={setTaxScheme} />
              </div>
              <div className="checkout-picker">
                <label className="field">
                  <span>Scan barcode or search product</span>
                  <input
                    ref={scanner}
                    value={barcode}
                    maxLength={160}
                    autoComplete="off"
                    placeholder="Scan or type a product name"
                    onChange={(event) => {
                      setBarcode(event.target.value);
                      setProductId("");
                    }}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") {
                        event.preventDefault();
                        scan();
                      }
                    }}
                  />
                </label>
                <button className="button outline" type="button" onClick={scan} disabled={!barcode.trim()}>Add scanned item</button>
              </div>
              <div className="checkout-picker">
                <Field label="Product">
                  <select value={productId} onChange={(event) => setProductId(event.target.value)}>
                    <option value="">Select a product</option>
                    {matchingProducts.slice(0, 100).map((product) => <option key={product.id} value={product.id}>{label(product)}</option>)}
                  </select>
                  {matchingProducts.length > 100 && <small className="form-help">Type more of the product name to narrow the list.</small>}
                </Field>
                <button className="button outline" type="button" disabled={!productId}
                  onClick={() => {
                    addProduct(matchingProducts.find((product) => String(product.id) === productId));
                    setProductId("");
                    setBarcode("");
                    scanner.current?.focus();
                  }}>
                  Add product
                </button>
              </div>
            </section>
            <section className="panel checkout-panel checkout-cart">
              <h3>Items in sale</h3>
              <p className="form-help">{cart.length} of 100 lines. Receipts must also fit within 64 KiB; long prescription details may require separate receipts.</p>
              {!cart.length && <p className="muted">The cart is empty.</p>}
              {cart.map((row) => {
                const unitPrice = priceForBuyer(row, buyer).unit_price_minor;
                const lineTotal = unitPrice != null && saleUnits(row.quantity) !== null
                  ? currency(BigInt(unitPrice) * BigInt(row.quantity)) : null;
                const available = availableFor(row.product.id);
                const selected = available.find((batch) => batch.id === row.batchId) || { ...row.batch, quantity: 0, status: "unavailable" };
                const options = available.some((batch) => batch.id === row.batchId)
                  ? available
                  : [...available, selected];
                return (
                  <div className="checkout-item" key={row.id}>
                    <div className="checkout-item-fields">
                      <div><strong>{label(row.product)}</strong><small>{unitPrice == null ? `Sale Price ${priceTier(buyer)} missing` : currency(BigInt(unitPrice)) + " per unit"}</small></div>
                      <Field label="Batch">
                        <select value={row.batchId} onChange={(event) => {
                          const batch = available.find((batch) => String(batch.id) === event.target.value);
                          if (batch) changeRow(row.id, { batchId: batch.id, batch });
                        }}>
                          {options.map((batch) => (
                            <option key={batch.id} value={batch.id} disabled={batch.quantity <= 0 || cart.some((line) => line.id !== row.id && line.batchId === batch.id)}>
                              {batch.number} · {batch.quantity} available · {batch.expiry_date}
                            </option>
                          ))}
                        </select>
                      </Field>
                      <Field label="Quantity" type="text" inputMode="numeric" pattern="[0-9]+" required
                        value={row.quantity} onChange={(event) => changeRow(row.id, { quantity: event.target.value })} />
                      <output className="line-total" aria-label={`Total for ${row.product.name}`}>{lineTotal ?? "—"}</output>
                      <button className="text-button" type="button" aria-label={`Remove ${row.product.name}`}
                        onClick={() => setCart((current) => current.filter((line) => line.id !== row.id))}>Remove</button>
                    </div>
                    {row.product.prescription_register && <PrescriptionFields prefix={row.id} label={`Prescription for ${row.product.name}`} />}
                  </div>
                );
              })}
            </section>
          </fieldset>
          {adds > 0 && <p role="status">Checking stock…</p>}
          <ErrorMessage error={error} />
          {cart.length === 0 && !adds && <button className="text-button" type="button" onClick={onSingleSale}>Record single-batch sale</button>}
        </div>
        <aside className="panel checkout-panel receipt-summary">
          <h3>Receipt preview</h3>
          <dl className="checkout-totals" aria-live="polite">
            <div><dt>Buyer</dt><dd>{buyerLabels[buyer]}</dd></div>
            <div><dt>Pricing</dt><dd>Sale Price {priceTier(buyer)}</dd></div>
            <div><dt>Income tax status</dt><dd>{taxLabels[taxStatus]}</dd></div>
            <div><dt>Subtotal</dt><dd>{hasMissingPrice || invalidQuantity ? "—" : currency(subtotal)}</dd></div>
            <div><dt>Tax</dt><dd>{tax == null || hasMissingPrice || invalidQuantity ? "—" : currency(tax)}</dd></div>
            <div><dt><strong>Total payable</strong></dt><dd><strong>{hasMissingPrice || missingTaxRate || invalidQuantity ? "—" : currency(subtotal + (tax ?? 0n))}</strong></dd></div>
          </dl>
          {invalidQuantity && <p className="form-help" role="status">Review quantities and available balances before saving.</p>}
          {hasMissingPrice && <p className="form-help" role="status">Ask the administrator to set the missing Sale Price {priceTier(buyer)} in Medicines.</p>}
          <div className="receipt-summary-actions">
            <button className="button" type="submit"
              disabled={!cart.length || !!adds || busy || (!pending && (hasMissingPrice || missingTaxRate || invalidQuantity))}>
              <Printer size={16} aria-hidden="true" />
              {busy ? "Saving…" : pending ? "Retry checkout" : "Save & view receipt"}
            </button>
            <button className="button outline" type="button" disabled={locked} onClick={() => scanner.current?.focus()}>Back to items</button>
            <button className="text-button" type="button" disabled={!!adds || locked} onClick={() => reloadPricing()}>Reload stock and pricing</button>
          </div>
        </aside>
      </form>
      {historyOpen && !invoice && (
        <section className="panel">
          <div className="table-toolbar">
            <Field label="Search saved receipts" placeholder="Receipt number or product name"
              value={historyQuery} maxLength={120} onChange={(event) => {
                setHistoryQuery(event.target.value);
                setHistoryPage(1);
              }} />
            <Field label="Buyer type">
              <select value={historyBuyer} onChange={(event) => {
                setHistoryBuyer(event.target.value);
                setHistoryPage(1);
              }}>
                <option value="">All buyers</option>
                {Object.entries(buyerLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </Field>
          </div>
          <ErrorMessage error={historyError} />
          {!history && !historyError && <p className="catalog-add" role="status">Loading receipts…</p>}
          {history && <Table columns={["Receipt", "Date and time", "Buyer", "Income tax status", "Pricing", "Total · PKR", "Action"]}
            rows={history.invoices}
            empty={historyQuery.trim() || historyBuyer ? "No matching receipts." : "No receipts recorded."}
            render={(row) => (
              <tr key={row.number}>
                <td>#{row.number}</td>
                <td>{new Date(row.sold_at).toLocaleString("en-PK", {timeZone: "Asia/Karachi"})}</td>
                <td>{buyerLabels[row.buyer_type] ?? "—"}</td>
                <td>{taxLabels[row.tax_status] ?? "—"}</td>
                <td>{row.sale_price ? `Sale Price ${row.sale_price}` : "—"}</td>
                <td>{row.total_pkr}</td>
                <td><button className="text-button" type="button" disabled={receiptLoading}
                  aria-label={`View receipt #${row.number}`} onClick={() => reprint(row.number)}>View receipt</button></td>
              </tr>
            )} />}
          {history?.pages > 1 && <div className="pagination">
            <button className="button outline" type="button" disabled={historyPage <= 1} onClick={() => setHistoryPage((page) => page - 1)}>Previous</button>
            <span>Page {historyPage} of {history.pages}</span>
            <button className="button outline" type="button" disabled={historyPage >= history.pages} onClick={() => setHistoryPage((page) => page + 1)}>Next</button>
          </div>}
        </section>
      )}
    </>
  );
}
