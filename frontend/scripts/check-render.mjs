import assert from "node:assert/strict";
import React from "react";
import { renderToString } from "react-dom/server";
import { createServer } from "vite";

// Exercise Vite's JSX transformation. A successful bundle alone does not catch
// missing React bindings when a component is actually rendered.
const server = await createServer({ server: { middlewareMode: true } });
try {
  const { default: App } = await server.ssrLoadModule("/src/App.jsx");
  const { default: Auth } = await server.ssrLoadModule("/src/Auth.jsx");
  const { default: Dashboard } =
    await server.ssrLoadModule("/src/Dashboard.jsx");
  const { default: Form } = await server.ssrLoadModule("/src/Forms.jsx");
  assert.match(
    renderToString(React.createElement(App)),
    /Opening Pharmacy Inventory/,
  );
  const homepage = renderToString(React.createElement(Auth, { onLogin() {} }));
  assert.match(homepage, /Staff sign in/);
  assert.match(homepage, /name="email"/);
  assert.match(homepage, /name="password"/);
  const data = {
    medicine_count: 0,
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
  const practicePreview = renderToString(
    React.createElement(Dashboard, { data: { ...data, practice_usable_units: 30356 } }),
  );
  assert.match(practicePreview, /Practice usable units/);
  assert.match(practicePreview, /30,356/);
  assert.match(practicePreview, /Live usable units: 0/);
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
  console.log(
    "Application, landing, dashboard and medicine form render successfully.",
  );
} finally {
  await server.close();
}
