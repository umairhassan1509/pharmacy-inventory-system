import { useEffect, useState } from "react";
import { api } from "./api";
import { Field } from "./components/UI";

export const buyerLabels = { customer: "Customer", shopkeeper: "Shopkeeper" };
export const taxLabels = { not_checked: "Not checked", filer: "Filer (ATL)", non_filer: "Non-filer" };
export const priceTier = (buyer) => buyer === "shopkeeper" ? 2 : 1;

export function priceForBuyer(quote, buyer) {
  return quote.buyer_pricing[buyer];
}

export function taxForAmount(subtotal, rate) {
  return rate == null ? null : (subtotal * BigInt(rate) + 5000n) / 10000n;
}

export function useSaleTax(enabled = true) {
  const [rates, setRates] = useState(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    let active = true;
    api("/sale-tax")
      .then((result) => { if (active) setRates(result.rates); })
      .catch((error) => { if (active) setError(error.message); });
    return () => { active = false; };
  }, [enabled, revision]);

  function reload() {
    setRates(null);
    setError("");
    setRevision((value) => value + 1);
  }
  return { rates, error, reload };
}

export function SaleTax({ status, onChange, rates, error }) {
  const notice = status === "not_checked" ? "Tax not assessed."
    : error || (!rates ? "Loading tax rate…" : rates[status] == null
      ? "Ask the administrator to set the applicable rate."
      : "Record the status after checking ATL.");
  return (
    <div className="sale-tax">
      <Field label="Income tax status">
        <select name="tax_status" value={status} onChange={(event) => onChange(event.target.value)}>
          {Object.entries(taxLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </Field>
      <a className="button outline" href="https://iris.fbr.gov.pk/" target="_blank" rel="noopener noreferrer"
        aria-label="Check ATL on FBR (opens in a new tab)">Check ATL</a>
      <p className="form-help" role="status">{notice}</p>
    </div>
  );
}

export default function SaleBuyer({ buyer, onChange }) {
  return (
    <fieldset className="sale-buyer">
      <legend>Buyer type</legend>
      <div className="buyer-options">
        {Object.entries(buyerLabels).map(([value, label]) => (
          <label key={value}>
            <input type="radio" name="buyer_type" value={value} checked={buyer === value}
              onChange={() => onChange(value)} />
            <span>{label}</span>
          </label>
        ))}
      </div>
      <p className="form-help" role="status">
        Sale Price {priceTier(buyer)} · {buyer === "shopkeeper" ? "Wholesale" : "Retail"}
      </p>
    </fieldset>
  );
}
