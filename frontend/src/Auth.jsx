import { useState } from "react";
import {
  Pill,
  ShieldCheck,
  CalendarClock,
  PackageCheck,
  Check,
} from "lucide-react";
import { api } from "./api";
import { ErrorMessage, Field } from "./components/UI";

export default function Auth({ onLogin }) {
  const [showLogin, setShowLogin] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const values = Object.fromEntries(new FormData(e.currentTarget));
    try {
      const result = await api("/auth/login", { method: "POST", body: values });
      onLogin(result.user);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="welcome-shell">
      <nav className="welcome-nav">
        <a className="brand" href="/">
          <span className="brand-mark">
            <Pill size={21} />
          </span>
          Pharmacy<span className="brand-sub">Inventory</span>
        </a>
        <span className="nav-caption">Stock care, made simple.</span>
        <button className="button outline" onClick={() => setShowLogin(true)}>
          Staff sign in
        </button>
      </nav>
      <section className={`welcome-hero ${showLogin ? "login-open" : ""}`}>
        <aside className="floating-card note">
          <span className="pin" />
          <p>
            A little planning.
            <br />
            Healthier stock.
            <br />
            Less waste.
          </p>
          <span className="note-check">
            <Check size={24} />
          </span>
        </aside>
        <aside className="floating-card expiry-note">
          <CalendarClock size={25} />
          <strong>Every batch matters.</strong>
          <p>
            Keep expiry dates
            <br />
            in clear view.
          </p>
          <span className="tiny-pill">FEFO guidance</span>
        </aside>
        {showLogin ? (
          <section className="login-card">
            <span className="eyebrow">WELCOME BACK</span>
            <h1>
              Your pharmacy,
              <br />
              in good order.
            </h1>
            <p>Sign in with your staff account.</p>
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
              <ErrorMessage error={error} />
              <button className="button full" disabled={busy}>
                {busy ? "Signing in…" : "Sign in"}
              </button>
            </form>
            <small>Need an account? Contact your administrator.</small>
          </section>
        ) : (
          <div className="hero-copy">
            <span className="hero-symbol">
              <Pill size={32} />
            </span>
            <h1>
              Organize, track, and care.
              <br />
              <span>Every batch in one place.</span>
            </h1>
            <p>A clearer view of your stock. A step ahead of expiry.</p>
            <button className="button" onClick={() => setShowLogin(true)}>
              Open your workspace
            </button>
            <div className="hero-assurance">
              <ShieldCheck size={15} /> Secure access for your pharmacy team
            </div>
          </div>
        )}
        <aside className="floating-card stock-note">
          <strong>
            <PackageCheck size={17} /> A clearer stock picture
          </strong>
          <div>
            <span>Medicine records</span>
            <Check size={16} />
          </div>
          <div>
            <span>Batch-wise tracking</span>
            <Check size={16} />
          </div>
          <div>
            <span>Low-stock alerts</span>
            <Check size={16} />
          </div>
        </aside>
        <aside className="floating-card team-note">
          <div className="avatar-stack">
            <span>Ph</span>
            <span>In</span>
            <span>Mg</span>
          </div>
          <strong>One connected team.</strong>
          <p>The right access for every role.</p>
        </aside>
      </section>
      <footer className="welcome-footer">
        <span>Pharmacy Inventory & Expiry Prevention System</span>
        <span>Built for everyday pharmacy care.</span>
      </footer>
    </main>
  );
}
