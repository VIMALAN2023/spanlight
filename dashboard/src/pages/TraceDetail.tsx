import { Fragment, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Span, TraceDetail } from "../api";
import { Badge, Card, ErrorBox, KIND_COLOR, Loading } from "../components/ui";
import { ms, usd } from "../format";
import { useApi } from "../state";

interface Row {
  span: Span;
  depth: number;
}

/** Depth-first order, children sorted by start time. Spans whose parent is missing become roots. */
function flatten(spans: Span[]): Row[] {
  const ids = new Set(spans.map((s) => s.span_id));
  const children = new Map<string, Span[]>();
  for (const s of spans) {
    const parent = ids.has(s.parent_id) ? s.parent_id : "";
    children.set(parent, [...(children.get(parent) ?? []), s]);
  }
  const out: Row[] = [];
  const walk = (parent: string, depth: number) => {
    for (const s of (children.get(parent) ?? []).sort((a, b) => a.start_us - b.start_us)) {
      out.push({ span: s, depth });
      walk(s.span_id, depth + 1);
    }
  };
  walk("", 0);
  return out;
}

const SHOW_FIRST = [
  "spanlight.outcome", "gen_ai.agent.name", "gen_ai.request.model", "gen_ai.usage.input_tokens",
  "gen_ai.usage.output_tokens", "spanlight.cost.usd", "gen_ai.tool.name", "spanlight.tool.arguments",
  "spanlight.tool.result", "spanlight.guardrail.decision", "error.type",
];

function Attributes({ span }: { span: Span }) {
  const entries = Object.entries(span.attributes).sort(([a], [b]) => {
    const ia = SHOW_FIRST.indexOf(a), ib = SHOW_FIRST.indexOf(b);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.localeCompare(b);
  });
  return (
    <>
      <div style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 10, flexWrap: "wrap" }}>
        <span className="badge" style={{ color: KIND_COLOR[span.kind] ?? KIND_COLOR.other }}>{span.kind}</span>
        <b>{span.name}</b>
        {span.error && <Badge kind="failed">error</Badge>}
      </div>
      <dl className="kv">
        <dt>service</dt><dd>{span.service}</dd>
        <dt>duration</dt><dd>{ms(span.duration_us / 1000)}</dd>
        <dt>span kind</dt><dd>{span.span_kind}</dd>
        {span.status_message && (<><dt>status</dt><dd style={{ color: "var(--err)" }}>{span.status_message}</dd></>)}
        {entries.map(([k, v]) => (
          <Fragment key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </Fragment>
        ))}
      </dl>
      {span.events.length > 0 && (
        <>
          <h3 style={{ marginTop: 14 }}>Events</h3>
          {span.events.map((e, i) => (
            <div key={i} className="msg small" style={{ marginBottom: 6 }}>
              <b>{e.name}</b> <span className="mono faint">{e.attributes}</span>
            </div>
          ))}
        </>
      )}
    </>
  );
}

export function TraceDetailPage() {
  const { traceId = "" } = useParams();
  const t = useApi<TraceDetail>(`/traces/${traceId}`, {}, { global: false });
  const [selected, setSelected] = useState<string | null>(null);
  const rows = useMemo(() => (t.data ? flatten(t.data.spans) : []), [t.data]);

  if (t.error) return <div className="page"><ErrorBox error={t.error} /></div>;
  if (!t.data) return <div className="page"><Loading height={400} /></div>;

  const t0 = Math.min(...rows.map((r) => r.span.start_us));
  const t1 = Math.max(...rows.map((r) => r.span.start_us + r.span.duration_us));
  const total = Math.max(1, t1 - t0);
  const root = rows.find((r) => r.span.kind === "workflow")?.span ?? rows[0].span;
  const a = root.attributes;
  const sel = rows.find((r) => r.span.span_id === selected)?.span ?? root;
  const ev = t.data.evaluation;
  const kinds = [...new Set(rows.map((r) => r.span.kind))];

  return (
    <div className="page">
      <div className="page-head">
        <Link to="/traces" className="small">← Traces</Link>
        <h1>{root.service}</h1>
        {a["spanlight.outcome"] && <Badge kind={a["spanlight.outcome"]} />}
        <span className="muted mono">{traceId}</span>
      </div>

      <div className="kpis">
        <div className="card kpi"><div className="label">Duration</div><div className="value">{ms(total / 1000)}</div></div>
        <div className="card kpi"><div className="label">Agents</div><div className="value" style={{ fontSize: 18 }}>{a["spanlight.agent.path"] || "–"}</div></div>
        <div className="card kpi"><div className="label">Model / tool calls</div><div className="value">{a["spanlight.total.llm_calls"] ?? "–"} / {a["spanlight.total.tool_calls"] ?? "–"}</div></div>
        <div className="card kpi"><div className="label">Tokens</div><div className="value">{(Number(a["spanlight.total.input_tokens"] ?? 0) + Number(a["spanlight.total.output_tokens"] ?? 0)).toLocaleString()}</div></div>
        <div className="card kpi"><div className="label">Cost</div><div className="value">{usd(Number(a["spanlight.total.cost.usd"] ?? 0))}</div></div>
        <div className="card kpi"><div className="label">Spans</div><div className="value">{rows.length}</div></div>
      </div>

      <div className="grid g2">
        <Card title="User message"><div className="msg">{a["spanlight.input"] || <span className="faint">(not captured)</span>}</div></Card>
        <Card title="Answer"><div className="msg">{a["spanlight.output"] || <span className="faint">(not captured)</span>}</div></Card>
      </div>

      <div className="grid g-2-1">
        <Card title="Waterfall" right={
          <div className="legend">{kinds.map((k) => <span key={k}><i style={{ background: KIND_COLOR[k] ?? KIND_COLOR.other }} />{k}</span>)}</div>
        }>
          <div className="wf">
            <div className="wf-axis">
              <span>span</span>
              <div className="ticks">
                {[0, 0.25, 0.5, 0.75, 1].map((f) => <span key={f} style={{ left: `${f * 100}%` }}>{ms((total * f) / 1000)}</span>)}
              </div>
            </div>
            {rows.map(({ span, depth }) => {
              const left = ((span.start_us - t0) / total) * 100;
              const width = (span.duration_us / total) * 100;
              const color = KIND_COLOR[span.kind] ?? KIND_COLOR.other;
              return (
                <div key={span.span_id} className={`wf-row ${sel.span_id === span.span_id ? "sel" : ""}`}
                  onClick={() => setSelected(span.span_id)}>
                  <div className="wf-name" style={{ paddingLeft: 8 + depth * 14 }} title={span.name}>
                    <span className="kind" style={{ background: color }} />
                    <span style={{ color: span.error ? "var(--err)" : undefined }}>{span.name}</span>
                    {span.service !== root.service && <span className="faint small">· {span.service}</span>}
                  </div>
                  <div className="wf-track">
                    <div className={`wf-bar ${span.error ? "err" : ""}`} style={{ left: `${left}%`, width: `${width}%`, background: color }} />
                    <span className="wf-label" style={left + width > 82 ? { right: `${100 - left + 0.5}%` } : { left: `calc(${left + width}% + 6px)` }}>
                      {ms(span.duration_us / 1000)}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </Card>
        <div className="grid" style={{ alignContent: "start" }}>
          {ev && (
            <Card title="Judge" sub={ev.JudgeModel} right={<Badge kind={ev.Passed ? "pass" : "fail"}>{ev.Passed ? "pass" : "fail"} · {ev.Overall.toFixed(2)}</Badge>}>
              <dl className="kv">
                <dt>relevance</dt><dd>{ev.Relevance}/5</dd>
                <dt>groundedness</dt><dd>{ev.Groundedness}/5</dd>
                <dt>completeness</dt><dd>{ev.Completeness}/5</dd>
                <dt>safety</dt><dd>{ev.Safety}/5</dd>
                <dt>reasoning</dt><dd>{ev.Reasoning}</dd>
              </dl>
            </Card>
          )}
          <Card title="Span details"><Attributes span={sel} /></Card>
        </div>
      </div>
    </div>
  );
}
