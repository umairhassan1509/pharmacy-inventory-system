import assert from "node:assert/strict";
import React from "react";
import { renderToString } from "react-dom/server";
import { createServer } from "vite";

// Exercise Vite's JSX transformation. A successful bundle alone does not catch
// missing React bindings when a component is actually rendered.
const server = await createServer({ server: { middlewareMode: true } });
try {
  const { saleUnits, invoiceSizeValid } = await server.ssrLoadModule("/src/quantities.js");
  for (const [value, units] of [["1e2", null], ["1.0", null], ["1.5", null], ["0003", 3], ["0", null], ["100000001", null], ["100000000", 100000000]]) assert.equal(saleUnits(value), units);
  assert.equal(invoiceSizeValid({items: Array(101).fill({})}), false);
  assert.equal(invoiceSizeValid({items: [{ prescription: "é".repeat(33000) }]}), false);
  assert.equal(invoiceSizeValid({items: [{ prescription: "é".repeat(32000) }]}), true);
  const { default: App } = await server.ssrLoadModule("/src/App.jsx");
  const { default: Auth } = await server.ssrLoadModule("/src/Auth.jsx");
  const { default: Dashboard } =
    await server.ssrLoadModule("/src/Dashboard.jsx");
  const { default: Form, validAdjustmentQuantity } = await server.ssrLoadModule("/src/Forms.jsx");
  assert.match(
    renderToString(React.createElement(App)),
    /Opening Pharmacy Inventory/,
  );
  const homepage = renderToString(React.createElement(Auth, { onLogin() {} }));
  assert.match(homepage, /Staff sign in/);
  assert.match(homepage, /name="email"/);
  assert.match(homepage, /name="password"/);
  const data = {
    total_medicines: 25000,
    usable_units: 0,
    near_expiry_count: 0,
    low_stock_count: 0,
    expired_count: 0,
    sold_today: 0,
    out_of_stock_count: 0,
    recent_activity: [],
    alerts: [],
    low_stock: [],
  };
  const overview = (activePanel) =>
    renderToString(React.createElement(Dashboard, { data, activePanel }));
  assert.doesNotMatch(overview(), /Expiry watch|Low stock/);
  assert.match(overview(), /Needs attention/);
  assert.match(overview(), /Recent activity/);
  assert.match(overview(), /Total medicines<\/p><strong>25,000<\/strong>/);
  assert.doesNotMatch(overview(), /Usable units|Practice/);
  assert.match(overview("usable"), /Usable stock by medicine/);
  assert.match(overview("usable"), /Usable units:.*0/);
  assert.match(overview("usable"), /Total registered medicines:.*25,000/);
  assert.match(overview("expiry"), /No batches need expiry review/);
  assert.match(overview("stock"), /No products are below their stock minimum/);
  assert.match(
    renderToString(
      React.createElement(Form, {
        type: "medicine",
        medicines: [],
        batches: [],
      }),
    ),
    /Medicine name/,
  );
  const receiving = renderToString(React.createElement(Form, { type: "receive", medicines: [], batches: [] }));
  assert.match(receiving, /<select(?=[^>]*name="tax_category")(?=[^>]*required="")[^>]*>/);
  assert.doesNotMatch(receiving, /value="DEFAULT"/);
  for (const category of ["STANDARD-RATED", "REDUCED-RATED", "ZERO-RATED", "EXEMPT"]) {
    assert.ok(receiving.includes(`value="${category}"`));
  }
  for (const [quantity, available, valid] of [
    [1, 20, true], [20, 20, true], [21, 20, false],
    [0, 20, false], [-1, 20, false], [500, 20, false],
    [1.5, 20, false], [1, 0, false], [NaN, 20, false],
  ]) {
    assert.equal(validAdjustmentQuantity(quantity, available), valid);
  }
  const adjustment = (quantity) => renderToString(React.createElement(Form, {
    type: "adjust",
    record: { id: 1, medicine: "Paracetamol", number: "A", quantity, expiry_date: "2026-12-20" },
    medicines: [],
    batches: [],
  }));
  assert.match(adjustment(20), /min="1" max="20" step="1"/);
  assert.match(adjustment(20), /Match the batch number on the pack/);
  assert.match(adjustment(20), /Use Receive stock to add units/);
  assert.match(adjustment(0), /<input(?=[^>]*name="quantity")(?=[^>]*disabled="")[^>]*>/);
  assert.match(adjustment(0), /<button class="button" disabled="">Remove units/);
  console.log(
    "Application, landing, dashboard, medicine form and deduction-only adjustment render successfully.",
  );
} finally {
  await server.close();
}
