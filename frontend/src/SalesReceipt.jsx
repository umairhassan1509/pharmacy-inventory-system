import { createPortal } from "react-dom";
import { buyerLabels } from "./SaleBuyer";
import { Modal } from "./components/UI";

function ReceiptContent({ invoice, className }) {
  return (
    <article className={className}>
      <h2>Pharmacy sales receipt</h2>
      <p>
        Receipt #{invoice.number}<br />
        {new Date(invoice.sold_at).toLocaleString()}<br />
        Served by {invoice.recorded_by}
        {invoice.buyer_type && <><br />Buyer: {buyerLabels[invoice.buyer_type]}</>}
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
        <div><dt>Discount ({invoice.discount_percent}%)</dt><dd>PKR {invoice.discount_pkr}</dd></div>
        <div><dt><strong>Total</strong></dt><dd><strong>PKR {invoice.total_pkr}</strong></dd></div>
      </dl>
    </article>
  );
}

export default function SalesReceipt({ invoice, onClose }) {
  const prescriptionNumbers = invoice.items.map((item) => item.register_number).filter(Boolean);
  return (
    <Modal title={`Receipt #${invoice.number}`} onClose={onClose}>
      <div className="receipt-preview">
        <ReceiptContent invoice={invoice} className="receipt-content" />
        {prescriptionNumbers.length > 0 && (
          <p>Prescription register entries {prescriptionNumbers.map((number) => `#${number}`).join(", ")}</p>
        )}
        <div className="button-row">
          <button className="button" type="button" onClick={() => window.print()}>Print receipt</button>
          <button className="button outline" type="button" onClick={onClose}>Close</button>
        </div>
      </div>
      {createPortal(<ReceiptContent invoice={invoice} className="receipt-content printed-receipt" />, document.body)}
    </Modal>
  );
}
