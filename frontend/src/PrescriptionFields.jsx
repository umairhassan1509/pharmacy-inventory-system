import { Field } from "./components/UI";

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

export function readPrescription(values, prefix = "") {
  const fields = [...prescriptionFields.map(([name]) => name), "prescription_date"];
  return {
    ...Object.fromEntries(fields.map((name) => [name, values.get(prefix + name)])),
    verified: values.has(prefix + "verified"),
  };
}

export default function PrescriptionFields({ prefix = "", label = "Prescription register" }) {
  return (
    <fieldset className="lookup-fields">
      <legend>{label}</legend>
      <div className="form-grid">
        {prescriptionFields.map(([name, title, maxLength, optional]) => (
          <Field
            key={name}
            name={prefix + name}
            label={title}
            maxLength={maxLength}
            autoComplete="off"
            required={!optional}
          />
        ))}
        <Field name={prefix + "prescription_date"} label="Prescription date" type="date" required />
      </div>
      <label className="check-label">
        <input type="checkbox" name={prefix + "verified"} required />
        I have checked the signed prescription and recorded its reference.
      </label>
    </fieldset>
  );
}
