import { NavLink, Outlet } from "react-router-dom";
import type { ServiceRow, Window } from "../api";
import { useApi, useFilters } from "../state";
import { Segmented } from "./ui";

const I = {
  overview: <path d="M3 13h4v8H3zM10 8h4v13h-4zM17 3h4v18h-4z" />,
  traces: <path d="M4 6h16M4 12h10M4 18h6M17 15l4 3-4 3" />,
  agents: <path d="M12 3v4M5 21v-4a3 3 0 013-3h8a3 3 0 013 3v4M12 14a4 4 0 100-8 4 4 0 000 8z" />,
  models: <path d="M12 2v20M17 6H9.5a3.5 3.5 0 000 7h5a3.5 3.5 0 010 7H6" />,
  quality: <path d="M9 12l2 2 4-4M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z" />,
  system: <path d="M4 4h16v12H4zM8 20h8M12 16v4" />,
};

const NAV: [string, string, keyof typeof I][] = [
  ["/", "Overview", "overview"],
  ["/traces", "Traces", "traces"],
  ["/agents", "Agents & tools", "agents"],
  ["/models", "Models & cost", "models"],
  ["/quality", "Quality & safety", "quality"],
  ["/system", "Infrastructure", "system"],
];

const WINDOWS: { value: Window; label: string }[] = [
  { value: "15m", label: "15m" },
  { value: "1h", label: "1h" },
  { value: "6h", label: "6h" },
  { value: "24h", label: "24h" },
  { value: "7d", label: "7d" },
];

export function Layout() {
  const f = useFilters();
  const services = useApi<ServiceRow[]>("/services", { service: undefined });

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <svg width="26" height="26" viewBox="0 0 32 32" aria-hidden>
            <rect width="32" height="32" rx="7" fill="var(--panel-2)" />
            <path d="M7 22h4l3-12 4 16 3-9h4" stroke="var(--accent)" strokeWidth="2.6" fill="none" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <div>
            Spanlight
            <small>agent observability</small>
          </div>
        </div>
        <nav className="nav">
          {NAV.map(([to, label, icon]) => (
            <NavLink key={to} to={to} end={to === "/"}>
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                {I[icon]}
              </svg>
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-foot">OpenTelemetry · ClickHouse · MCP</div>
      </aside>
      <div className="main">
        <header className="topbar">
          <select value={f.service} onChange={(e) => f.setService(e.target.value)} aria-label="Service">
            <option value="">All services</option>
            {(services.data ?? []).map((s) => (
              <option key={s.service} value={s.service}>{s.service}</option>
            ))}
          </select>
          <Segmented value={f.window} options={WINDOWS} onChange={f.setWindow} />
          <div className="spacer" />
          <span className={`live ${f.live ? "on" : ""}`} onClick={() => f.setLive(!f.live)} title="Auto-refresh every 15 s">
            <span className="dot" /> {f.live ? "Live" : "Paused"}
          </span>
          <button className="btn" onClick={f.refresh}>Refresh</button>
        </header>
        <Outlet />
      </div>
    </div>
  );
}
