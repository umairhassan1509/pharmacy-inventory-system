import { useEffect, useState } from "react";
import { api, operationKey } from "./api";
import { ErrorMessage, Field } from "./components/UI";

export default function RecordForm({
  type,
  record,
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
  const [key] = useState(operationKey);
  const [role, setRole] = useState(record?.role || "inventory");
  useEffect(() => {
    if (type !== "sale" || !medicine) return;
    let cancelled = false;
    api(`/fefo/${medicine}`)
      .then((result) => {
        if (!cancelled) {
          setSuggestion(result.batch);
          setBatch(String(result.batch?.id || ""));
        }
      })
      .catch((e) => {
        if (!cancelled) setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, [type, medicine]);
  async function submit(e) {
    e.preventDefault();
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
      await api(paths[type], {
        method:
          (record && ["medicine", "user"].includes(type)) || type === "settings"
            ? "PUT"
            : "POST",
        body: values,
      });
      onSaved();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  const selectMedicine = (
    <Field label="Medicine">
      <select
        name="medicine_id"
        value={medicine}
        onChange={(e) => setMedicine(e.target.value)}
        required
      >
        <option value="" disabled>
          Select medicine
        </option>
        {medicines.map((m) => (
          <option value={m.id} key={m.id}>
            {m.name} · {m.strength}
          </option>
        ))}
      </select>
    </Field>
  );
  return (
    <form className="record-form" onSubmit={submit}>
      {type === "medicine" && (
        <>
          <Field
            label="Medicine name"
            name="name"
            required
            maxLength={120}
            defaultValue={record?.name}
          />
          <div className="form-grid">
            <Field
              label="Category"
              name="category"
              required
              maxLength={80}
              defaultValue={record?.category}
            />
            <Field
              label="Strength"
              name="strength"
              placeholder="e.g. 500 mg"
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
            <fieldset className="lookup-fields">
              <legend>Medicine lookup details</legend>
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
            required
          />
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
        <button className="button" disabled={busy}>
          {busy ? "Saving…" : "Save record"}
        </button>
      </div>
    </form>
  );
}
