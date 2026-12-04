export function productByBarcode(medicines, barcode) {
  const code = barcode.trim().toUpperCase();
  if (!code) return undefined;
  const exact = medicines.find((item) => item.barcode === code);
  if (exact) return exact;

  // Some scanners omit the leading zero when returning an EAN-13.
  const alternate = /^0[0-9]{13}$/.test(code) ? code.slice(1) : `0${code}`;
  if (/^0?[0-9]{13}$/.test(code)) {
    return medicines.find((item) => item.barcode === alternate);
  }
}
