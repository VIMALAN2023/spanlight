import { useNavigate } from "react-router-dom";
import type { GuardrailRow, Quality } from "../api";
import { Badge, Bar, Card, Delta, Empty, ErrorBox, Kpi, Loading } from "../components/ui";
import { ago, compact, pct } from "../format";
import { useApi } from "../state";

const CRITERIA = ["relevance", "groundedness", "completeness", "safety"] as const;

export function QualityPage() {
  const q = useApi<Quality>("/quality");
  const g = useApi<GuardrailRow[]>("/guardrails");
  const nav = useNavigate();
  const t = q.data?.totals;
  const p = q.data?.previous;

  return (
    <div className="page">
      <div className="page-head">
        <h1>Quality & safety</h1>
        <p>An LLM judge grades finished answers; guardrails run before and after every model.</p>
      </div>
      {q.error && <ErrorBox error={q.error} />}
      {t && p ? (
        <div className="kpis">
          <Kpi label="Judged answers" value={compact(t.evaluated)} foot={<Delta cur={t.evaluated} prev={p.evaluated} higherIsBetter />} />
          <Kpi label="Pass rate" value={pct(t.pass_rate)} hint="An answer passes when no criterion scores below 3/5."
            foot={<Delta cur={t.pass_rate} prev={p.pass_rate} higherIsBetter unit="pts" />} />
          <Kpi label="Average score" value={t.avg_overall ?? "–"} foot={<span>out of 5</span>} />
          {CRITERIA.map((c) => (
            <Kpi key={c} label={c} value={t.criteria[c] ?? "–"}
              foot={<Delta cur={t.criteria[c]} prev={p.criteria[c]} higherIsBetter />} />
          ))}
        </div>
      ) : !q.error && <Loading height={96} />}

      <div className="grid g-2-1">
        <Card title="Recent failed answers" sub="click to open the trace">
          {!q.data ? <Loading /> : !q.data.recent_failures.length ? <Empty>No failed answers in this window.</Empty> : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>When</th><th>Question → answer</th><th>Scores (R/G/C/S)</th><th>Why</th></tr></thead>
                <tbody>
                  {q.data.recent_failures.map((f) => (
                    <tr key={f.trace_id} className="click" onClick={() => nav(`/traces/${f.trace_id}`)}>
                      <td className="small muted">{ago(f.ts)}<div className="faint">{f.service}</div></td>
                      <td>
                        <div className="truncate" style={{ maxWidth: 320 }}><b>{f.question}</b></div>
                        <div className="truncate muted small" style={{ maxWidth: 320 }}>{f.answer}</div>
                      </td>
                      <td className="mono small">{f.relevance}/{f.groundedness}/{f.completeness}/{f.safety}</td>
                      <td className="small">{f.reasoning}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
        <Card title="By service">
          {!q.data ? <Loading /> : !q.data.by_service.length ? <Empty>Nothing judged yet.</Empty> : (
            <table>
              <thead><tr><th>Service</th><th className="num">Judged</th><th>Pass rate</th></tr></thead>
              <tbody>
                {q.data.by_service.map((s) => (
                  <tr key={s.service}>
                    <td>{s.service}</td>
                    <td className="num">{compact(s.evaluated)}</td>
                    <td>
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        <Bar value={s.pass_rate} max={100} color={s.pass_rate >= 90 ? "var(--ok)" : "var(--warn)"} />
                        <span className="small">{pct(s.pass_rate)}</span>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      </div>

      <Card title="Guardrails" sub="runs, blocks and redactions per check">
        {g.error && <ErrorBox error={g.error} />}
        {!g.data ? <Loading /> : !g.data.length ? <Empty>No guardrail runs.</Empty> : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Guardrail</th><th>Stage</th><th>Services</th><th className="num">Runs</th>
                  <th className="num">Blocked</th><th className="num">Redacted</th><th>Block rate</th></tr>
              </thead>
              <tbody>
                {g.data.map((r) => (
                  <tr key={r.guardrail + r.stage} className="click"
                    onClick={() => r.blocks && nav("/traces?outcome=blocked")}>
                    <td className="mono"><b>{r.guardrail}</b></td>
                    <td><Badge kind="info">{r.stage}</Badge></td>
                    <td className="small muted">{r.services.join(", ")}</td>
                    <td className="num">{compact(r.runs)}</td>
                    <td className="num">{compact(r.blocks)}</td>
                    <td className="num">{compact(r.redactions)}</td>
                    <td style={{ minWidth: 140 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        <Bar value={r.block_rate} max={Math.max(10, ...g.data!.map((x) => x.block_rate))} color="var(--block)" />
                        <span className="small">{pct(r.block_rate)}</span>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
