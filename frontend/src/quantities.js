// Keep displayed totals, stock bounds, and JSON quantities on the same rules.
export function saleUnits(value) {
  if (typeof value !== "string" || !/^[0-9]+$/.test(value)) return null;
  const units = Number(value);
  return Number.isSafeInteger(units) && units >= 1 && units <= 100000000 ? units : null;
}

export const MAX_INVOICE_LINES = 100;
export const MAX_REQUEST_BYTES = 65536;
export function invoiceSizeValid(payload) {
  return payload.items.length <= MAX_INVOICE_LINES &&
    new TextEncoder().encode(JSON.stringify(payload)).length <= MAX_REQUEST_BYTES;
}
export function pharmacyDate() {
  const parts = new Intl.DateTimeFormat("en-CA", {timeZone: "Asia/Karachi", year: "numeric", month: "2-digit", day: "2-digit"}).formatToParts();
  const get = (type) => parts.find((p) => p.type === type).value;
  return `${get("year")}-${get("month")}-${get("day")}`;
}
