import { useEffect, useState } from "react";
import { api } from "./api";
import { Field } from "./components/UI";

export const buyerLabels = { customer: "Customer", shopkeeper: "Shopkeeper" };
export const taxLabels = { not_checked: "Not checked", filer: "Filer (ATL)", non_filer: "Non-filer" };
export const schemeLabels = { "236g": "FBR §236G", "236h": "FBR §236H" };
const atlUrl = "https://iris.fbr.gov.pk/";
export const priceTier = (buyer) => buyer === "shopkeeper" ? 2 : 1;

export function priceForBuyer(quote, buyer) {
  return quote.buyer_pricing[buyer];
}

export function taxForAmount(subtotal, rate) {
  return rate == null ? null : (subtotal * BigInt(rate) + 5000n) / 10000n;
}

export function useSaleTax(enabled = true) {
  const [rates, setRates] = useState(null);
  const [schemes, setSchemes] = useState({});
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    let active = true;
    api("/sale-tax")
      .then((result) => {
        if (!active) return;
        setRates(result.rates);
        setSchemes(result.schemes ?? {});
      })
      .catch((error) => { if (active) setError(error.message); });
    return () => { active = false; };
  }, [enabled, revision]);

  function reload() {
    setRates(null);
    setError("");
    setRevision((value) => value + 1);
  }
  return { rates, schemes, error, reload };
}

export function selectedTaxRate(tax, status, scheme) {
  if (status === "not_checked" || !tax.rates) return null;
  return (scheme === "configured" ? tax.rates : tax.schemes[scheme]?.rates)?.[status] ?? null;
}

export function SaleTax({ status, onChange, tax, buyer, scheme, onScheme }) {
  const [atlMessage, setAtlMessage] = useState("");
  const rate = selectedTaxRate(tax, status, scheme);
  const notice = status === "not_checked" ? "Tax not assessed."
    : tax.error || (!tax.rates ? "Loading tax rate…" : rate == null
      ? "Ask the administrator to set the applicable rate."
      : `Applied rate: ${(rate / 100).toFixed(2)}%.`);
  async function openAtl(event) {
    const desktop = window.pywebview?.api;
    if (!desktop?.open_atl) return;
    event.preventDefault();
    setAtlMessage("");
    try {
      const result = await desktop.open_atl();
      if (result === "error") setAtlMessage("Could not open FBR. Open iris.fbr.gov.pk in Chrome.");
      if (result === "default") setAtlMessage("Chrome was unavailable. FBR opened in your default browser.");
    } catch {
      setAtlMessage("Could not open FBR. Open iris.fbr.gov.pk in Chrome.");
    }
  }
  return (
    <div className="sale-tax">
      <Field label="Income tax status">
        <select name="tax_status" value={status} onChange={(event) => {
          if (event.target.value === "not_checked") onScheme("configured");
          onChange(event.target.value);
        }}>
          {Object.entries(taxLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </Field>
      <a className="button outline" href={atlUrl} target="_blank" rel="noopener noreferrer"
        onClick={openAtl} aria-label="Check ATL on FBR (opens outside the app)">Check ATL</a>
      {buyer === "shopkeeper" && status !== "not_checked" && (
        <div className="tax-classification"><Field label="Tax classification">
          <select value={scheme} onChange={(event) => onScheme(event.target.value)}>
            <option value="configured">Pharmacy-configured rate</option>
            {Object.entries(tax.schemes).map(([value, { label }]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </Field></div>
      )}
      <p className="form-help" role="status">{notice}</p>
      {scheme !== "configured" && <p className="form-help">FBR Tax Year 2027. Select only if this section applies to the whole bill.</p>}
      {atlMessage && <p className="form-help" role="status">{atlMessage}</p>}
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
