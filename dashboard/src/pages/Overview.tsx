import { Link, useNavigate } from "react-router-dom";
import type { Briefing, Finding, Overview, SeriesPoint, ServiceRow } from "../api";
import { CostChart, LatencyChart, RequestsChart, TokensChart } from "../components/charts";
import { Badge, Card, Delta, Empty, ErrorBox, HealthDot, Kpi, Loading } from "../components/ui";
import { compact, ms, pct, usd } from "../format";
import { useApi, useFilters } from "../state";

function linkFor(f: Finding): string {
  const { page, ...params } = f.link;
  const path = page === "overview" ? "/" : `/${page}`;
  const qs = new URLSearchParams(params as Record<string, string>).toString();
  return qs ? `${path}?${qs}` : path;
}

function Copilot() {
  const b = useApi<Briefing>("/insights");
  return (
    <Card title="Ops copilot" sub="what changed vs the previous window"
      right={b.data && <span className="faint small">written by {b.data.generated_by}</span>}>
      {b.error && <ErrorBox error={b.error} />}
      {!b.data && !b.error && <Loading height={60} />}
      {b.data && (
        <div className="copilot" style={{ padding: 0 }}>
          <div className="summary">{b.data.summary}</div>
          {b.data.findings.map((f, i) => (
            <div className="finding" key={i}>
              <Badge kind={f.severity} />
              <div>
                <div className="t">{f.title}</div>
                <div className="d">{f.detail}</div>
                <div className="s">→ {f.suggestion}</div>
              </div>
              <Link to={linkFor(f)} className="small">Investigate</Link>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

function Kpis({ o }: { o: Overview }) {
  const c = o.current;
  const p = o.previous;
  const q = o.quality;
  return (
    <div className="kpis">
      <Kpi label="Requests" value={compact(c.requests)} hint="One request = one user message, end to end."
        foot={<><Delta cur={c.requests} prev={p.requests} higherIsBetter /> <span>{compact(c.sessions)} sessions</span></>} />
      <Kpi label="Success rate" value={pct(c.success_rate, 2)}
        hint="success ÷ (success + failed). Guardrail blocks are excluded; see block rate."
        foot={<><Delta cur={c.success_rate} prev={p.success_rate} higherIsBetter unit="pts" /> <span>{compact(c.failed)} failed</span></>} />
      <Kpi label="p95 latency" value={ms(c.p95_ms)} hint="95th percentile of successful requests, end to end."
        foot={<><Delta cur={c.p95_ms} prev={p.p95_ms} higherIsBetter={false} /> <span>p50 {ms(c.p50_ms)}</span></>} />
      <Kpi label="Spend" value={usd(c.cost_usd)} hint="Sum of per-call cost recorded on each model span."
        foot={<><Delta cur={c.cost_usd} prev={p.cost_usd} higherIsBetter={false} /> <span>{usd(c.cost_per_request)}/req</span></>} />
      <Kpi label="Block rate" value={pct(c.block_rate)} hint="Requests stopped by a guardrail ÷ all requests."
        foot={<><Delta cur={c.block_rate} prev={p.block_rate} higherIsBetter={false} unit="pts" /> <span>{compact(c.blocked)} blocked</span></>} />
      <Kpi label="Answer quality" value={pct(q.pass_rate)} hint="Share of judged answers with no criterion below 3/5."
        foot={<span>{compact(q.evaluated)} judged · avg {q.avg_overall ?? "–"}/5</span>} />
    </div>
  );
}

function Services() {
  const s = useApi<ServiceRow[]>("/services", { service: undefined });
  const { setService } = useFilters();
  const nav = useNavigate();
  if (s.error) return <ErrorBox error={s.error} />;
  if (!s.data) return <Loading />;
  if (!s.data.length) return <Empty>No services have reported yet.</Empty>;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Service</th><th>Health</th><th className="num">Requests</th><th className="num">Success</th>
            <th className="num">p95</th><th className="num">Block rate</th>
            <th className="num" title="Error budget burn rate against a 99% success SLO. 1x = on budget.">Burn rate</th>
            <th className="num">Spend</th>
          </tr>
        </thead>
        <tbody>
          {s.data.map((r) => (
            <tr key={r.service} className="click" onClick={() => { setService(r.service); nav("/traces"); }}>
              <td><b>{r.service}</b></td>
              <td><HealthDot health={r.health} /></td>
              <td className="num">{compact(r.requests)}</td>
              <td className="num">{pct(r.success_rate, 2)}</td>
              <td className="num" style={{ color: r.p95_ms > r.slo_p95_ms ? "var(--warn)" : undefined }}>{ms(r.p95_ms)}<div className="faint small">SLO {ms(r.slo_p95_ms)}</div></td>
              <td className="num">{pct(r.block_rate)}</td>
              <td className="num" style={{ color: (r.burn_rate ?? 0) > 1 ? "var(--err)" : undefined }}>
                {r.burn_rate == null ? "–" : `${r.burn_rate}x`}
              </td>
              <td className="num">{usd(r.cost_usd)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function OverviewPage() {
  const o = useApi<Overview>("/overview");
  const ts = useApi<{ points: SeriesPoint[] }>("/timeseries");
  const { service } = useFilters();

  if (o.error) {
    return (
      <div className="page">
        <ErrorBox error={o.error} />
        <p className="muted">Is the stack running? <code>docker compose up</code> starts everything, including traffic.</p>
      </div>
    );
  }
  return (
    <div className="page">
      <div className="page-head">
        <h1>{service || "All services"}</h1>
        <p>Requests, reliability, latency, spend and answer quality.</p>
      </div>
      <Copilot />
      {o.data ? <Kpis o={o.data} /> : <Loading height={96} />}
      <div className="grid g2">
        <Card title="Requests by outcome">{ts.data ? <RequestsChart points={ts.data.points} /> : <Loading height={220} />}</Card>
        <Card title="Latency" sub="successful requests">{ts.data ? <LatencyChart points={ts.data.points} /> : <Loading height={220} />}</Card>
        <Card title="Spend">{ts.data ? <CostChart points={ts.data.points} /> : <Loading height={220} />}</Card>
        <Card title="Tokens">{ts.data ? <TokensChart points={ts.data.points} /> : <Loading height={220} />}</Card>
      </div>
      <Card title="Services" sub="against a 99% success SLO and a per-service p95 target · click to see traces"><Services /></Card>
    </div>
  );
}
