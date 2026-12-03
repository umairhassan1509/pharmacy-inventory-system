import { useEffect, useState } from "react";
import { api, operationKey } from "./api";
import { ErrorMessage, Field } from "./components/UI";

const prescriptionFields = [
  ["patient_name", "Patient name", 120],
  ["patient_address", "Patient address", 250],
  ["collector_name", "Person collecting the medicine", 120],
  ["collector_address", "Collector address (if different)", 250, true],
  ["collector_phone", "Collector phone (optional)", 40, true],
  ["prescriber_name", "Prescriber name", 120],
  ["prescriber_registration", "Prescriber registration number (optional)", 80, true],
  ["prescription_reference", "Prescription or filing reference", 120],
  ["manufacturer", "Manufacturer", 120],
];

function amount(value) {
  return `${value / 100n}.${String(value % 100n).padStart(2, "0")}`;
}

export default function RecordForm({
  type,
  record,
  brand,
  category,
  medicines,
  batches,
  canEditLookup = false,
  onSaved,
  onClose,
}) {
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const [medicine, setMedicine] = useState(
    String(record?.medicine_id || medicines[0]?.id || ""),
  );
  const [batch, setBatch] = useState(String(record?.id || ""));
  const [suggestion, setSuggestion] = useState(null);
  const [pricing, setPricing] = useState(null);
  const [pricingRevision, setPricingRevision] = useState(0);
  const [saleQuantity, setSaleQuantity] = useState("");
  const priced = pricing?.unit_price_minor != null;
  const subtotal = priced && /^[0-9]{1,9}$/.test(saleQuantity)
    ? BigInt(pricing.unit_price_minor) * BigInt(saleQuantity)
    : null;
  const reduction = subtotal === null
    ? null
    : (subtotal * BigInt(pricing.discount_bps) + 5000n) / 10000n;
  const [barcode, setBarcode] = useState("");
  const registered = type === "sale" && medicines.find(
    (item) => item.id === Number(medicine),
  )?.prescription_register;
  function selectProduct(id) {
    if (id === medicine) return;
    setSuggestion(null);
    setPricing(null);
    setBatch("");
    setMedicine(id);
  }
  function findBarcode() {
    const scanned = barcode.trim().toUpperCase();
    const product = scanned && medicines.find((item) => item.barcode === scanned);
    if (!product) {
      setError("Barcode is not registered. Add it to the product in Medicines first.");
      return;
    }
    setError("");
    selectProduct(String(product.id));
    setBarcode("");
  }
  const [key] = useState(operationKey);
  const [role, setRole] = useState(record?.role || "inventory");
  useEffect(() => {
    if (type !== "sale" || !medicine) return;
    let cancelled = false;
    api(`/fefo/${medicine}`)
      .then((result) => {
        if (!cancelled) {
          setSuggestion(result.batch);
          setPricing(result.pricing);
          setBatch((previous) => previous || String(result.batch?.id || ""));
        }
      })
      .catch((e) => {
        if (!cancelled) setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, [type, medicine, pricingRevision]);
  async function submit(e) {
    e.preventDefault();
    if (type === "sale" && !pricing) return;
    setBusy(true);
    setError("");
    const values = Object.fromEntries(new FormData(e.currentTarget));
    for (const key of [
      "minimum_stock",
      "medicine_id",
      "batch_id",
      "quantity",
      "near_expiry_days",
      "reorder_days",
    ])
      if (key in values) values[key] = Number(values[key]);
    if ("conditions" in values) {
      values.conditions = values.conditions.split(/\r?\n/).map((name) => name.trim()).filter(Boolean);
    }
    if (type === "medicine" && canEditLookup)
      values.prescription_register = values.prescription_register === "on";
    if (registered) {
      const fields = [...prescriptionFields.map(([name]) => name), "prescription_date"];
      values.prescription = Object.fromEntries(fields.map((name) => [name, values[name]]));
      values.prescription.verified = values.verified === "on";
      for (const name of [...fields, "verified"]) delete values[name];
    }
    if (type === "sale") values.expected_pricing = pricing;
    if (type === "user") values.active = values.active === "true";
    const paths = {
      medicine: `/medicines${record ? `/${record.id}` : ""}`,
      receive: "/receipts",
      sale: "/sales",
      adjust: "/adjustments",
      user: `/users${record ? `/${record.id}` : ""}`,
      settings: "/settings",
    };
    if (["receive", "sale", "adjust"].includes(type)) values.request_key = key;
    try {
      const result = await api(paths[type], {
        method:
          (record && ["medicine", "user"].includes(type)) || type === "settings"
            ? "PUT"
            : "POST",
        body: values,
      });
      onSaved(result);
    } catch (e) {
      setError(e.message);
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
    <form className="record-form" onSubmit={submit}>
      {type === "medicine" && (
        <>
          <Field
            label="Medicine name / product variant"
            name="name"
            required
            maxLength={120}
            defaultValue={record?.name}
          />
          <div className="form-grid">
            <Field label="Brand / product family">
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
            <Field
              label="Unit sale price (PKR)"
              name="unit_price"
              type="number"
              min="0"
              max="9999999.99"
              step="0.01"
              defaultValue={record?.unit_price ?? ""}
            />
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
                defaultValue={record?.generic_name ?? ""}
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
          {selectMedicine}
          <Field label="Batch number" name="number" maxLength={80} required />
          <Field
            label="Quantity received"
            name="quantity"
            type="number"
            min="1"
            max="100000000"
            required
          />
          <div className="form-grid">
            <Field
              label="Purchase date"
              name="purchase_date"
              type="date"
              defaultValue={new Date().toLocaleDateString("en-CA")}
              required
            />
            <Field
              label="Expiry date"
              name="expiry_date"
              type="date"
              required
            />
          </div>
          <p className="form-help">
            To receive more of an existing batch, enter its matching batch
            number and dates.
          </p>
        </>
      )}
      {type === "sale" && (
        <>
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
              {batches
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
            type="number"
            min="1"
            max={batches.find((b) => b.id === Number(batch))?.quantity || 1}
            value={saleQuantity}
            onChange={(event) => setSaleQuantity(event.target.value)}
            required
          />
          <section className="lookup-fields" aria-label="Configured sale pricing">
            {pricing && (
              <>
                <p>Fixed discount: <strong>{amount(BigInt(pricing.discount_bps))}%</strong></p>
                {priced ? (
                  <>
                    <p>Unit price: PKR {amount(BigInt(pricing.unit_price_minor))}</p>
                    {subtotal !== null && (
                      <p>Discount: PKR {amount(reduction)} · <strong>Total: PKR {amount(subtotal - reduction)}</strong></p>
                    )}
                  </>
                ) : (
                  <p>{pricing.discount_bps > 0 ? "An administrator must set a unit price before this sale." : "No unit price is configured for this product."}</p>
                )}
              </>
            )}
            <button
              className="text-button"
              type="button"
              disabled={busy || !medicine}
              onClick={() => {
                setPricing(null);
                setError("");
                setPricingRevision((revision) => revision + 1);
              }}
            >
              Reload pricing
            </button>
          </section>
          {registered && (
            <fieldset className="lookup-fields" key={medicine}>
              <legend>Prescription register</legend>
              <div className="form-grid">
                {prescriptionFields.map(([name, label, maxLength, optional]) => (
                  <Field
                    key={name}
                    name={name}
                    label={label}
                    maxLength={maxLength}
                    autoComplete="off"
                    required={!optional}
                  />
                ))}
                <Field name="prescription_date" label="Prescription date" type="date" required />
              </div>
              <label className="check-label">
                <input type="checkbox" name="verified" required />
                I have checked the signed prescription and recorded its reference.
              </label>
            </fieldset>
          )}
        </>
      )}
      {type === "adjust" && (
        <>
          <p className="form-help">
            {record.medicine} · {record.number} · {record.quantity} units
            available
          </p>
          <input type="hidden" name="batch_id" value={record.id} />
          <Field
            label="Quantity change (+ receive / − remove)"
            name="quantity"
            type="number"
            min={-record.quantity}
            max="100000000"
            required
          />
          <Field label="Reason">
            <textarea name="reason" maxLength={255} required rows="3" />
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
              {["admin", "inventory", "pharmacist", "manager"].map((r) => (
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
          <Field
            label="Fixed sale discount (%)"
            name="discount_percent"
            type="number"
            min="0"
            max="100"
            step="0.01"
            required
            defaultValue={record.discount_percent ?? "0.00"}
          />
          <p className="form-help">
            The configured percentage applies to future sales.
          </p>
          <p className="form-help">
            Reorder target is the greater of twice the minimum stock and
            projected demand, using the last 30 days of sales. Usable stock is
            deducted from this target.
          </p>
        </>
      )}
      <ErrorMessage error={error} />
      <div className="modal-actions">
        <button
          type="button"
          className="button outline"
          onClick={onClose}
          disabled={busy}
        >
          Cancel
        </button>
        <button className="button" disabled={busy || (type === "sale" && (!pricing || (!priced && pricing.discount_bps > 0)))}>
          {busy ? "Saving…" : "Save record"}
        </button>
      </div>
    </form>
  );
}
