import { saleUnits, pharmacyDate, invoiceSizeValid } from "./quantities";
import { useEffect, useState } from "react";
import { api, operationKey } from "./api";
import { productByBarcode } from "./barcodes";
import { ErrorMessage, Field } from "./components/UI";
import SaleBuyer, { SaleTax, priceForBuyer, priceTier, taxForAmount, selectedTaxRate, useSaleTax } from "./SaleBuyer";
import PrescriptionFields, { readPrescription } from "./PrescriptionFields";

function amount(value) {
  return `${value / 100n}.${String(value % 100n).padStart(2, "0")}`;
}

export function validAdjustmentQuantity(quantity, available) {
  return Number.isInteger(quantity) && quantity > 0 && quantity <= available;
}

export default function RecordForm({
  type,
  record,
  brand,
  family,
  category,
  medicines,
  batches,
  referenceProduct,
  initialMedicine,
  canEditLookup = false,
  prescriptionOnly = false,
  onSaved,
  onClose,
  onLockChange,
}) {
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const [medicine, setMedicine] = useState(
    String(initialMedicine || record?.medicine_id || medicines[0]?.id || ""),
  );
  const [batch, setBatch] = useState(String(record?.id || ""));
  const [suggestion, setSuggestion] = useState(null);
  const [quote, setQuote] = useState(null);
  const [buyer, setBuyer] = useState("customer");

  const [taxStatus, setTaxStatus] = useState("not_checked");
  const saleTax = useSaleTax(type === "sale");
  const [taxScheme, setTaxScheme] = useState("configured");
  const [pendingSale, setPendingSale] = useState(null);
  const pricing = pendingSale?.items[0].expected_pricing ?? (quote ? priceForBuyer(quote, buyer) : null);
  const taxRate = pendingSale ? pendingSale.expected_tax_bps : selectedTaxRate(saleTax, taxStatus, taxScheme);
  const missingTaxRate = taxStatus !== "not_checked" && taxRate == null;
  const [pricingRevision, setPricingRevision] = useState(0);
  const [saleQuantity, setSaleQuantity] = useState("");
  const priced = pricing?.unit_price_minor != null;
  const subtotal = priced && saleUnits(saleQuantity) !== null
    ? BigInt(pricing.unit_price_minor) * BigInt(saleQuantity)
    : null;
  const tax = subtotal === null ? null : taxForAmount(subtotal, taxRate);
  const selectedBatch = quote?.batches?.find((b) => b.id === Number(batch));
  const cannotSell = !medicine || !priced || missingTaxRate || !selectedBatch || saleUnits(saleQuantity) === null || saleUnits(saleQuantity) > selectedBatch.quantity;
  useEffect(() => {
    onLockChange?.(busy || !!pendingSale);
    return () => onLockChange?.(false);
  }, [busy, pendingSale, onLockChange]);
  const [barcode, setBarcode] = useState("");
  const registered = type === "sale" && medicines.find(
    (item) => item.id === Number(medicine),
  )?.prescription_register;
  function selectProduct(id) {
    setError("");
    setBarcode("");
    if (id === medicine) return;
    setSuggestion(null);
    setQuote(null);
    setBatch("");
    setSaleQuantity("");
    setMedicine(id);
  }
  function findBarcode() {
    const product = productByBarcode(medicines, barcode);
    if (!product) {
      selectProduct("");
      setError("Barcode is not registered. Add it to the product in Medicines first.");
      return;
    }
    setError("");
    selectProduct(String(product.id));
    setBarcode("");
  }
  const [key, setKey] = useState(operationKey);
  const [role, setRole] = useState(record?.role || "inventory");
  useEffect(() => {
    if (type !== "sale" || !medicine || pendingSale) return;
    let cancelled = false;
    api(`/fefo/${medicine}`)
      .then((result) => {
        if (!cancelled) {
          setSuggestion(result.batch);
          setQuote(result);
          setBatch((previous) => previous || String(result.batch?.id || ""));
        }
      })
      .catch((e) => {
        if (!cancelled) setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, [type, medicine, pricingRevision, batches, pendingSale]);
  async function submit(e) {
    e.preventDefault();
    if (busy || (type === "receive" && !medicine) || (type === "sale" && cannotSell && !pendingSale)) return;
    setBusy(true);
    setError("");
    const form = new FormData(e.currentTarget);
    const values = Object.fromEntries(form);
    for (const key of [
      "minimum_stock",
      "medicine_id",
      "batch_id",
      "quantity",
      "near_expiry_days",
      "reorder_days",
    ])
      if (key in values) values[key] = Number(values[key]);
    if (type === "adjust") {
      if (!validAdjustmentQuantity(values.quantity, record.quantity)) {
        setError("Enter the number of units to remove, up to the quantity in this batch.");
        setBusy(false);
        return;
      }
      values.quantity = -values.quantity;
    }
    if ("conditions" in values) {
      values.conditions = values.conditions.split(/\r?\n/).map((name) => name.trim()).filter(Boolean);
    }
    if (type === "medicine" && "identity_correction" in values) values.identity_correction = values.identity_correction === "on";
    if (type === "medicine" && canEditLookup)
      values.prescription_register = values.prescription_register === "on";
    if (registered) {
      values.prescription = readPrescription(form);
      for (const name of Object.keys(values.prescription)) delete values[name];
    }
    const salePayload = type === "sale" ? pendingSale ?? {
      request_key: key,
      buyer_type: buyer,
      tax_status: taxStatus,
      expected_tax_bps: taxRate,
      ...(taxScheme !== "configured" && { tax_scheme: taxScheme }),
      items: [{
        batch_id: values.batch_id,
        quantity: values.quantity,
        expected_pricing: pricing,
        ...(registered && { prescription: values.prescription }),
      }],
    } : null;
    if (salePayload && !invoiceSizeValid(salePayload)) {
      setError("Receipt exceeds the request size limit. Shorten the prescription details.");
      setBusy(false);
      return;
    }
    if (type === "user") values.active = values.active === "true";
    const paths = {
      medicine: `/medicines${record ? `/${record.id}` : ""}`,
      receive: "/receipts",
      sale: "/invoices",
      adjust: "/adjustments",
      user: `/users${record ? `/${record.id}` : ""}`,
      settings: "/settings",
    };
    if (["receive", "adjust"].includes(type)) values.request_key = key;
    try {
      const result = await api(paths[type], {
        method:
          (record && ["medicine", "user"].includes(type)) || type === "settings"
            ? "PUT"
            : "POST",
        body: salePayload ?? values,
        ...(salePayload && { signal: AbortSignal.timeout(20000) }),
      });
      onSaved(result);
    } catch (e) {
      if (salePayload && (!e.status || e.status >= 500)) {
        setPendingSale(salePayload);
        setError("Sale status is unknown. Retry the same sale to avoid recording it twice.");
      } else {
        setPendingSale(null);
        if (salePayload) { setKey(operationKey()); setPricingRevision((r) => r + 1); }
        setError(e.message);
      }
    } finally {
      setBusy(false);
    }
  }
  const selectMedicine = (
    <>
      <div className="button-row barcode-row">
        <Field
          label="Scan or enter product barcode"
          type="text"
          maxLength={64}
          value={barcode}
          onChange={(event) => setBarcode(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              findBarcode();
            }
          }}
        />
        <button className="button outline" type="button" onClick={findBarcode}>
          Select barcode
        </button>
      </div>
      <Field label="Product / medicine">
        <select
          name="medicine_id"
          value={medicine}
          onChange={(event) => selectProduct(event.target.value)}
          required
        >
          <option value="" disabled>Select product</option>
          {medicines.map((item) => (
            <option value={item.id} key={item.id}>
              {[item.brand, item.name, item.strength].filter(Boolean).join(" · ")}
            </option>
          ))}
        </select>
      </Field>
    </>
  );
  return (
    <form className={type === "receive" ? "record-form receiving-form" : "record-form"} onSubmit={submit}>
      <fieldset className="record-fields" disabled={busy || !!pendingSale}>
      {type === "medicine" && (
        <>
          {referenceProduct?.reference_key && <input type="hidden" name="reference_key" value={referenceProduct.reference_key} />}
          {record && <label className="check-label"><input type="checkbox" name="identity_correction" /> Confirm any identity changes are label corrections only, not a different formulation or pack.</label>}
          {referenceProduct && <p className="form-help">
            DRAP {referenceProduct.registration} · {referenceProduct.holder}. Enter the strength, pack and barcode from the product label.
          </p>}
          <Field
            label="Medicine name / product variant"
            name="name"
            required
            maxLength={120}
            defaultValue={record?.name ?? referenceProduct?.name}
          />
          <div className="form-grid">
            <Field label="Brand">
              <input
                name="brand"
                list="catalog-brands"
                maxLength={120}
                defaultValue={record?.brand ?? brand ?? ""}
              />
              <datalist id="catalog-brands">
                {[...new Set(medicines.map((item) => item.brand).filter(Boolean))].sort().map(
                  (name) => <option key={name} value={name} />,
                )}
              </datalist>
            </Field>
            <Field
              label="Variant barcode"
              name="barcode"
              maxLength={64}
              defaultValue={record?.barcode ?? ""}
              onKeyDown={(event) => {
                if (event.key === "Enter") event.preventDefault();
              }}
            />
          </div>
          <div className="form-grid">
            <Field
              label="Category"
              name="category"
              required
              maxLength={80}
              defaultValue={record?.category ?? category}
            />
            <Field
              label="Strength or pack size"
              name="strength"
              placeholder="e.g. 500 mg or 200 mL"
              required
              maxLength={80}
              defaultValue={record?.strength}
            />
          </div>
          <Field label="Product family">
            <input name="family" list="catalog-families" maxLength={120}
              placeholder="e.g. Shampoo" defaultValue={record?.family ?? family ?? ""} />
            <datalist id="catalog-families">
              {[...new Set(medicines.map((item) => item.family).filter(Boolean))].sort().map(
                (name) => <option key={name} value={name} />,
              )}
            </datalist>
          </Field>
          <Field
            label="Minimum stock level"
            name="minimum_stock"
            type="number"
            required
            min="0"
            max="100000000"
            defaultValue={record?.minimum_stock ?? 10}
          />
          {canEditLookup && (
            <div className="form-grid">
              <Field label="Sale Price 1 · Retail (PKR)" name="unit_price"
                type="number" min="0" max="9999999.99" step="0.01"
                defaultValue={record?.unit_price ?? ""} />
              <Field label="Sale Price 2 · Wholesale (PKR)" name="wholesale_price"
                type="number" min="0" max="9999999.99" step="0.01"
                defaultValue={record?.wholesale_price ?? ""} />
            </div>
          )}
          {canEditLookup && (
            <fieldset className="lookup-fields">
              <legend>Prescription and medicine details</legend>
              <label className="check-label">
                <input
                  type="checkbox"
                  name="prescription_register"
                  defaultChecked={record?.prescription_register}
                />
                Require a prescription register entry for each sale
              </label>
              <p className="form-help">
                Have a pharmacist verify these details against the product label and approved indications.
                Record all active ingredients, including the salt and component strengths where applicable.
              </p>
              <Field
                label="Generic name / active ingredients"
                name="generic_name"
                maxLength={160}
                defaultValue={record?.generic_name ?? (referenceProduct?.composition.length <= 160 ? referenceProduct.composition : "")}
              />
              <div className="form-grid">
                <Field label="Dosage form" name="dosage_form" maxLength={80} defaultValue={record?.dosage_form ?? ""} />
                <Field label="Administration route" name="route" maxLength={80} defaultValue={record?.route ?? ""} />
                <Field label="Release type" name="release_type" maxLength={80} defaultValue={record?.release_type ?? ""} />
              </div>
              <Field label="Linked disease names (one per line)">
                <textarea
                  name="conditions"
                  rows={3}
                  maxLength={4840}
                  defaultValue={(record?.conditions ?? []).join("\n")}
                />
              </Field>
            </fieldset>
          )}
        </>
      )}
      {type === "receive" && (
        <>
          <div className="receiving-product">
            {selectMedicine}
            <Field label="Tax category">
              <select name="tax_category" defaultValue="" required>
                <option value="" disabled>Select tax category</option>
                <option value="STANDARD-RATED">Standard-rated</option>
                <option value="REDUCED-RATED">Reduced-rated</option>
                <option value="ZERO-RATED">Zero-rated</option>
                <option value="EXEMPT">Exempt</option>
              </select>
            </Field>
          </div>
          <div className="receiving-batch" key={medicine}>
            <Field label="Batch number" name="number" maxLength={80} required />
            <Field
              label="Purchase date"
              name="purchase_date"
              type="date"
              defaultValue={pharmacyDate()}
              required
            />
            <Field label="Manufacturing date (MFG)" name="manufacturing_date" type="date" />
            <Field
              label="Expiry date"
              name="expiry_date"
              type="date"
              required
            />
            <Field
              label="Quantity received"
              name="quantity"
              type="number"
              min="1"
              max="100000000"
              required
            />
          </div>
        </>
      )}
      {type === "sale" && (
        <>
          {prescriptionOnly && (
            <p className="form-help">
              {medicines.length
                ? "Save the dispensing record with the customer details and deduct the quantity from the selected batch."
                : "An administrator must mark a product for the prescription register in Medicines before you can record it here."}
            </p>
          )}
          <div className="form-grid">
            <SaleBuyer buyer={buyer} onChange={(value) => { setBuyer(value); setTaxScheme("configured"); }} />
            <SaleTax status={taxStatus} onChange={setTaxStatus} tax={saleTax} buyer={buyer} scheme={taxScheme} onScheme={setTaxScheme} />
          </div>
          {selectMedicine}
          <div className="fefo-hint">
            {suggestion
              ? `FEFO suggests ${suggestion.number}, expiring ${suggestion.expiry_date}.`
              : "No eligible batch is available."}
          </div>
          <Field label="Batch to sell">
            <select
              name="batch_id"
              required
              value={batch}
              onChange={(e) => setBatch(e.target.value)}
            >
              <option value="" disabled>
                Select batch
              </option>
              {(quote?.batches || [])
                .filter(
                  (b) =>
                    b.medicine_id === Number(medicine) &&
                    b.quantity > 0 &&
                    b.status !== "expired",
                )
                .map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.number} · {b.quantity} available · {b.expiry_date}
                  </option>
                ))}
            </select>
          </Field>
          <Field
            label="Quantity sold"
            name="quantity"
            type="text"
            inputMode="numeric"
            pattern="[0-9]+"
            value={saleQuantity}
            onChange={(event) => setSaleQuantity(event.target.value)}
            required
          />
          <section className="lookup-fields" aria-label="Configured sale pricing">
            {pricing && (
              <>
                <p><strong>Sale Price {priceTier(buyer)}</strong></p>
                {priced ? (
                  <>
                    <p>Unit price: PKR {amount(BigInt(pricing.unit_price_minor))}</p>
                    {subtotal !== null && (
                      <p>Tax: {tax === null ? "—" : "PKR " + amount(tax)} · <strong>Total: PKR {amount(subtotal + (tax ?? 0n))}</strong></p>
                    )}
                  </>
                ) : (
                  <p>Sale Price {priceTier(buyer)} is missing. An administrator can set it in Medicines.</p>
                )}
              </>
            )}
            <button
              className="text-button"
              type="button"
              disabled={busy || !medicine}
              onClick={() => {
                setQuote(null);
                setError("");
                setPricingRevision((revision) => revision + 1);
                saleTax.reload();
              }}
            >
              Reload pricing
            </button>
          </section>
          {registered && <PrescriptionFields key={medicine} />}
        </>
      )}
      {type === "adjust" && (
        <>
          <p className="form-help">
            {[record.brand, record.medicine, record.strength].filter(Boolean).join(" · ")} (#{record.medicine_id})
            <br />Batch {record.number} · Expiry {record.expiry_date} · {record.quantity} units in batch
          </p>
          <p className="form-help">Match the batch number on the pack. For damage, count only the packs you physically found damaged. A near-expiry date alone needs no adjustment.</p>
          <input type="hidden" name="batch_id" value={record.id} />
          <Field
            label="Units to remove"
            name="quantity"
            type="number"
            min={1}
            max={record.quantity}
            step="1"
            disabled={record.quantity <= 0}
            required
          />
          <p className="form-help">Use Receive stock to add units to a batch.</p>
          <Field label="Reason">
            <textarea name="reason" placeholder="e.g. Damaged seal" maxLength={255} required rows="3" />
          </Field>
        </>
      )}
      {type === "user" && (
        <>
          <Field
            label="Full name"
            name="name"
            required
            maxLength={100}
            defaultValue={record?.name}
          />
          <Field
            label="Email address"
            name="email"
            type="email"
            required
            maxLength={254}
            defaultValue={record?.email}
          />
          <Field
            label={record ? "New password (optional)" : "Password"}
            name="password"
            type="password"
            autoComplete="new-password"
            required={!record}
            minLength={12}
            maxLength={128}
          />
          <Field label="Role">
            <select
              name="role"
              value={role}
              onChange={(e) => setRole(e.target.value)}
            >
              {(record?.role === "admin" ? ["admin"] : ["inventory", "pharmacist", "manager"]).map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </Field>
          <p className="form-help">
            {
              {
                admin: "Full access, including accounts and settings.",
                inventory: "Manage medicines, receive and adjust stock.",
                pharmacist: "View stock and expiry alerts, record sales.",
                manager: "View stock and export reports.",
              }[role]
            }
          </p>
          <Field label="Account status">
            <select name="active" defaultValue={String(record?.active ?? true)}>
              <option value="true">Active</option>
              <option value="false">Disabled</option>
            </select>
          </Field>
        </>
      )}
      {type === "settings" && (
        <>
          {record.backup_available && (
            <p className="form-help"><a className="button outline" href="/api/backups/local">Download database backup</a></p>
          )}
          <Field
            label="Near-expiry alert window (days)"
            name="near_expiry_days"
            type="number"
            min="1"
            max="365"
            required
            defaultValue={record.near_expiry_days}
          />
          <Field
            label="Reorder planning window (days)"
            name="reorder_days"
            type="number"
            min="1"
            max="365"
            required
            defaultValue={record.reorder_days}
          />
          <fieldset className="lookup-fields">
            <legend>Receipt income tax rates</legend>
            <div className="form-grid">
              <Field label="Filer tax rate (%)" name="filer_tax_percent" type="number"
                min="0" max="100" step="0.01" defaultValue={record.filer_tax_percent ?? ""} />
              <Field label="Non-filer tax rate (%)" name="non_filer_tax_percent" type="number"
                min="0" max="100" step="0.01" defaultValue={record.non_filer_tax_percent ?? ""} />
            </div>
            <p className="form-help">Enter the applicable rates for your pharmacy. Leave blank until confirmed.</p>
          </fieldset>
          <p className="form-help">
            Reorder target is the greater of twice the minimum stock and
            projected demand, using the last 30 days of sales. Usable stock is
            deducted from this target.
          </p>
        </>
      )}
      </fieldset>
      <ErrorMessage error={error} />
      <div className="modal-actions">
        {type === "receive" && (
          <p className="form-help receiving-note">Use the category on the purchase invoice. For an existing batch, use the same batch number and dates.</p>
        )}
        <button
          type="button"
          className="button outline"
          onClick={onClose}
          disabled={busy || !!pendingSale}
        >
          Cancel
        </button>
        <button className="button" disabled={busy || (type === "receive" && !medicine) || (type === "sale" && cannotSell && !pendingSale) || (type === "adjust" && record.quantity <= 0)}>
          {busy ? "Saving…" : pendingSale ? "Retry sale" : type === "sale" ? "Save & view receipt" : type === "adjust" ? "Remove units" : "Save record"}
        </button>
      </div>
    </form>
  );
}
