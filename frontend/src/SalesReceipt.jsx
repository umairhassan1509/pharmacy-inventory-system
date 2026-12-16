import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { buyerLabels, schemeLabels, taxLabels } from "./SaleBuyer";

function ReceiptContent({ invoice, className }) {
  return (
    <article className={className}>
      <h2>Pharmacy sales receipt</h2>
      <p>
        Receipt #{invoice.number}<br />
        {new Date(invoice.sold_at).toLocaleString("en-PK", {timeZone: "Asia/Karachi"})}<br />
        Served by {invoice.recorded_by}
        {invoice.buyer_type && <><br />Buyer: {buyerLabels[invoice.buyer_type]}</>}
        {invoice.sale_price && <><br />Pricing: Sale Price {invoice.sale_price}</>}
        {invoice.tax_status && <><br />Income tax status: {taxLabels[invoice.tax_status]}</>}
        {schemeLabels[invoice.tax_scheme] && <><br />Tax classification: {schemeLabels[invoice.tax_scheme]}</>}
      </p>
      <table aria-label="Receipt items">
        <thead><tr><th scope="col">Item / batch</th><th scope="col">Qty</th><th scope="col">Unit PKR</th><th scope="col">Total PKR</th></tr></thead>
        <tbody>
          {invoice.items.map((item, index) => (
            <tr key={index}>
              <td>{[item.brand, item.name, item.strength].filter(Boolean).join(" · ")}<small>Batch {item.batch_number}</small></td>
              <td>{item.quantity}</td>
              <td>{item.unit_price_pkr}</td>
              <td>{item.total_pkr}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <dl>
        <div><dt>Subtotal</dt><dd>PKR {invoice.subtotal_pkr}</dd></div>
        {!invoice.sale_price && invoice.discount_percent != null &&
          <div><dt>Discount ({invoice.discount_percent}%)</dt><dd>PKR {invoice.discount_pkr}</dd></div>}
        {invoice.tax_status && (
          <div><dt>{invoice.tax_percent == null ? "Tax" : `Tax (${invoice.tax_percent}%)`}</dt>
            <dd>{invoice.tax_pkr == null ? "Not assessed" : `PKR ${invoice.tax_pkr}`}</dd></div>
        )}
        <div><dt><strong>Total</strong></dt><dd><strong>PKR {invoice.total_pkr}</strong></dd></div>
      </dl>
    </article>
  );
}

export default function SalesReceipt({ invoice, onClose }) {
  const heading = useRef(null);
  const [printError, setPrintError] = useState("");
  const [printing, setPrinting] = useState(false);
  useEffect(() => { heading.current?.focus(); }, [invoice.number]);

  async function printReceipt() {
    const desktop = window.pywebview?.api;
    if (!desktop?.print_receipt) {
      window.print();
      return;
    }
    setPrintError("");
    setPrinting(true);
    try {
      if (!await desktop.print_receipt()) {
        setPrintError("Windows print preview could not open. This receipt is saved and can be reopened.");
      }
    } catch {
      setPrintError("Windows print preview could not open. This receipt is saved and can be reopened.");
    } finally {
      setPrinting(false);
    }
  }
  const prescriptionNumbers = invoice.items.map((item) => item.register_number).filter(Boolean);
  return (
    <section className="panel receipt-page" aria-label={`Receipt #${invoice.number}`}>
      <header className="panel-header"><h2 ref={heading} tabIndex={-1}>Receipt #{invoice.number}</h2></header>
      <div className="receipt-preview">
        <ReceiptContent invoice={invoice} className="receipt-content" />
        {prescriptionNumbers.length > 0 && (
          <p>Prescription register entries {prescriptionNumbers.map((number) => `#${number}`).join(", ")}</p>
        )}
        {printError && <p role="alert">{printError}</p>}
        <div className="button-row">
          <button className="button" type="button" onClick={printReceipt} disabled={printing}>Print receipt</button>
          <button className="button outline" type="button" onClick={onClose}>Close</button>
        </div>
      </div>
      {createPortal(<ReceiptContent invoice={invoice} className="receipt-content printed-receipt" />, document.body)}
    </section>
  );
}
