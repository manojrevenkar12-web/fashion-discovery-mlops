import type { ReactNode } from "react";
import "./ui.css";

export function Skeleton({ rows = 4, label }: { rows?: number; label: string }) {
  return (
    <div className="skeleton" role="status" aria-label={label}>
      {Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton-row" style={{ width: `${92 - i * 9}%` }} />)}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="state state-error" role="alert">
      <p className="state-title">The study results could not be loaded</p>
      <p className="state-body">{message}. Run <code>fdm export</code> to write <code>public/data</code>, then try again.</p>
      <button className="button" onClick={onRetry}>Try again</button>
    </div>
  );
}

export function EmptyState({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="state">
      <p className="state-title">{title}</p>
      <p className="state-body">{children}</p>
    </div>
  );
}

export function Section({ title, lede, children }: { title: string; lede?: ReactNode; children: ReactNode }) {
  return (
    <section className="section">
      <h2>{title}</h2>
      {lede && <p className="lede">{lede}</p>}
      {children}
    </section>
  );
}

export function Verdict({ ok, yes = "Pass", no = "Stop" }: { ok: boolean; yes?: string; no?: string }) {
  return <span className={ok ? "verdict verdict-ok" : "verdict verdict-no"}>{ok ? yes : no}</span>;
}

export function Figure({ value, label, tone }: { value: string; label: ReactNode; tone?: "good" | "bad" }) {
  return (
    <div className={`figure ${tone ? `figure-${tone}` : ""}`}>
      <strong className="num">{value}</strong>
      <span>{label}</span>
    </div>
  );
}
