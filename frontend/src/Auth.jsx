import { useState } from "react";
import { Pill } from "lucide-react";
import { api } from "./api";
import { ErrorMessage, Field } from "./components/UI";

export default function Auth({ onLogin, sessionError }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const values = Object.fromEntries(new FormData(e.currentTarget));
    try {
      await api("/auth/session");
      const result = await api("/auth/login", { method: "POST", body: values });
      onLogin(result.user);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="welcome-shell">
      <header className="welcome-header">
        <div className="brand">
          <span className="brand-mark">
            <Pill size={20} aria-hidden="true" />
          </span>
          <span>Pharmacy Inventory System</span>
        </div>
      </header>
      <main className="welcome-main">
        <section className="login-card" aria-labelledby="sign-in-title">
          <h1 id="sign-in-title">Staff sign in</h1>
          <p>Enter your staff credentials to access the pharmacy workspace.</p>
          <form onSubmit={submit}>
            <Field
              label="Email address"
              name="email"
              type="email"
              autoComplete="username"
              required
              maxLength={254}
            />
            <Field
              label="Password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              maxLength={128}
            />
            <ErrorMessage error={error || sessionError} />
            <button className="button full" type="submit" disabled={busy}>
              {busy ? "Signing in…" : "Sign in"}
            </button>
          </form>
          <p className="login-help">Need an account? Contact your administrator.</p>
        </section>
      </main>
    </div>
  );
}
