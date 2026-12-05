import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import type { Outcome, TraceRow } from "../api";
import { Badge, Card, Empty, ErrorBox, Loading, Segmented } from "../components/ui";
import { ago, ms, usd } from "../format";
import { useApi, useFilters } from "../state";

type OutcomeFilter = "" | Outcome;
type Sort = "recent" | "slowest" | "costliest";

export function TracesPage() {
  const [params, setParams] = useSearchParams();
  const { setService } = useFilters();
  const outcome = (params.get("outcome") ?? "") as OutcomeFilter;
  const sort = (params.get("sort") ?? "recent") as Sort;
  const [q, setQ] = useState(params.get("q") ?? "");
  const [debounced, setDebounced] = useState(q);
  const nav = useNavigate();

  // Links from the copilot can carry ?service=..; adopt it as the global filter.
  useEffect(() => {
    const svc = params.get("service");
    if (svc) {
      setService(svc);
      params.delete("service");
      setParams(params, { replace: true });
    }
  }, [params, setParams, setService]);

  useEffect(() => {
    const id = setTimeout(() => setDebounced(q), 300);
    return () => clearTimeout(id);
  }, [q]);

  const set = (k: string, v: string) => {
    if (v) params.set(k, v);
    else params.delete(k);
    setParams(params, { replace: true });
  };

  const traces = useApi<TraceRow[]>("/traces", { outcome, sort, q: debounced, limit: 200 });

  return (
    <div className="page">
      <div className="page-head">
        <h1>Traces</h1>
        <p>Every user request, with what each agent, model and tool did.</p>
      </div>
      <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
        <Segmented<OutcomeFilter> value={outcome} onChange={(v) => set("outcome", v)} options={[
          { value: "", label: "All" }, { value: "success", label: "Success" },
          { value: "failed", label: "Failed" }, { value: "blocked", label: "Blocked" },
        ]} />
        <Segmented<Sort> value={sort} onChange={(v) => set("sort", v === "recent" ? "" : v)} options={[
          { value: "recent", label: "Recent" }, { value: "slowest", label: "Slowest" }, { value: "costliest", label: "Costliest" },
        ]} />
        <input type="search" placeholder="Search messages or paste a trace id" value={q} onChange={(e) => setQ(e.target.value)}
          style={{ minWidth: 280, flex: 1, maxWidth: 420 }} />
      </div>
      <Card>
        {traces.error && <ErrorBox error={traces.error} />}
        {!traces.data && !traces.error && <Loading height={300} />}
        {traces.data && !traces.data.length && <Empty>No traces match these filters.</Empty>}
        {traces.data && traces.data.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>When</th><th>Service</th><th>User message</th><th>Agents</th><th>Outcome</th>
                  <th className="num">Duration</th><th className="num">Tokens</th><th className="num">Cost</th>
                  <th className="num" title="LLM-as-judge overall score (1-5)">Quality</th>
                </tr>
              </thead>
              <tbody>
                {traces.data.map((t) => (
                  <tr key={t.trace_id} className="click" onClick={() => nav(`/traces/${t.trace_id}`)}>
                    <td className="muted small" title={new Date(t.ts).toLocaleString()}>{ago(t.ts)}</td>
                    <td className="small">{t.service}</td>
                    <td><div className="truncate">{t.input || <span className="faint">(content capture off)</span>}</div></td>
                    <td className="small muted">{t.agents || "–"}</td>
                    <td>
                      <Badge kind={t.outcome} />
                      {t.blocked_by && <div className="faint small">{t.blocked_by}</div>}
                      {t.error_type && <div className="faint small">{t.error_type}</div>}
                    </td>
                    <td className="num">{ms(t.duration_ms)}</td>
                    <td className="num">{t.tokens.toLocaleString()}</td>
                    <td className="num">{usd(t.cost_usd)}</td>
                    <td className="num">
                      {t.eval_score == null ? <span className="faint">–</span> : (
                        <span style={{ color: t.eval_passed ? "var(--ok)" : "var(--err)", fontWeight: 600 }}>
                          {t.eval_score.toFixed(1)}
                        </span>
                      )}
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
