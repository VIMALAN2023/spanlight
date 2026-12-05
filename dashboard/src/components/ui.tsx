import type { ReactNode } from "react";
import { delta } from "../format";

export function Card({ title, sub, right, children, className = "" }: {
  title?: ReactNode; sub?: ReactNode; right?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={`card ${className}`}>
      {(title || right) && (
        <div className="card-head">
          {title && <h2>{title}</h2>}
          {sub && <span className="sub">{sub}</span>}
          {right && <div className="right">{right}</div>}
        </div>
      )}
      <div className="card-body">{children}</div>
    </section>
  );
}

/** `higherIsBetter` decides the colour: a rising error rate is red even though it went "up". */
export function Delta({ cur, prev, higherIsBetter, unit = "%" }: {
  cur: number | null | undefined; prev: number | null | undefined; higherIsBetter: boolean; unit?: "%" | "pts";
}) {
  if (cur == null || prev == null) return <span className="delta flat">no baseline</span>;
  const d = unit === "pts" ? cur - prev : delta(cur, prev);
  if (d == null) return <span className="delta flat">no baseline</span>;
  if (Math.abs(d) < 0.05) return <span className="delta flat">±0</span>;
  const good = d > 0 === higherIsBetter;
  const arrow = d > 0 ? "▲" : "▼";
  return (
    <span className={`delta ${good ? "good" : "bad"}`}>
      {arrow} {Math.abs(d).toFixed(1)}
      {unit === "pts" ? " pts" : "%"}
    </span>
  );
}

export function Kpi({ label, value, foot, hint }: { label: string; value: ReactNode; foot?: ReactNode; hint?: string }) {
  return (
    <div className="card kpi" title={hint}>
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {foot && <div className="foot">{foot}</div>}
    </div>
  );
}

export function Badge({ kind, children }: { kind: string; children?: ReactNode }) {
  return <span className={`badge ${kind}`}>{children ?? kind}</span>;
}

export function HealthDot({ health }: { health: string }) {
  return (
    <span className={`badge ${health}`}>
      <span className="hdot" /> {health}
    </span>
  );
}

export function Bar({ value, max, color }: { value: number; max: number; color: string }) {
  const w = max > 0 ? Math.max(2, (value / max) * 100) : 0;
  return (
    <div className="bar">
      <span style={{ width: `${w}%`, background: color }} />
    </div>
  );
}

export function Loading({ height = 120 }: { height?: number }) {
  return <div className="skeleton" style={{ height }} />;
}

export function ErrorBox({ error }: { error: string }) {
  return <div className="error-box">{error}</div>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}

export function Segmented<T extends string>({ value, options, onChange }: {
  value: T; options: { value: T; label: string }[]; onChange: (v: T) => void;
}) {
  return (
    <div className="seg" role="tablist">
      {options.map((o) => (
        <button key={o.value} className={o.value === value ? "on" : ""} onClick={() => onChange(o.value)} role="tab"
          aria-selected={o.value === value}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export const KIND_COLOR: Record<string, string> = {
  workflow: "var(--k-workflow)",
  agent: "var(--k-agent)",
  llm: "var(--k-llm)",
  tool: "var(--k-tool)",
  guardrail: "var(--k-guardrail)",
  mcp: "var(--k-mcp)",
  other: "var(--k-other)",
};
