import { useEffect, useRef } from "react";
import { X, PackageOpen } from "lucide-react";

export function Field({ label, children, ...props }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children || <input {...props} />}
    </label>
  );
}
export function Modal({ title, onClose, children }) {
  const dialog = useRef(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const previous = document.activeElement;
    const root = dialog.current;
    const selector =
      "button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href]";
    root.querySelector(selector)?.focus();
    function handleKey(event) {
      if (event.key === "Escape") close.current();
      if (event.key !== "Tab") return;
      const elements = [...root.querySelectorAll(selector)].filter(
        (element) => element.type !== "hidden",
      );
      const first = elements[0];
      const last = elements[elements.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first?.focus();
      }
    }
    const oldOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("keydown", handleKey);
      document.body.style.overflow = oldOverflow;
      previous?.focus();
    };
  }, []);
  return (
    <div
      className="modal-backdrop"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <section
        className="modal"
        ref={dialog}
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <header>
          <h2>{title}</h2>
          <button
            className="icon-button"
            onClick={onClose}
            aria-label="Close dialog"
          >
            <X size={20} />
          </button>
        </header>
        {children}
      </section>
    </div>
  );
}
export function Empty({ text = "No records yet." }) {
  return (
    <div className="empty">
      <PackageOpen size={32} />
      <p>{text}</p>
    </div>
  );
}
export function Badge({ status }) {
  return (
    <span className={`badge ${status}`}>
      {{
        near_expiry: "Near expiry",
        expired: "Expired",
        normal: "Normal",
        received: "Received",
        sold: "Sold",
        adjusted: "Adjusted",
      }[status] || status}
    </span>
  );
}
export function Table({ columns, rows, render, empty }) {
  return rows.length ? (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>{rows.map(render)}</tbody>
      </table>
    </div>
  ) : (
    <Empty text={empty} />
  );
}
export function ErrorMessage({ error }) {
  return error ? (
    <p role="alert" className="error">
      {error}
    </p>
  ) : null;
}
