import type { ModelRow, SeriesPoint } from "../api";
import { CostChart, HBar } from "../components/charts";
import { Card, Empty, ErrorBox, Loading } from "../components/ui";
import { compact, ms, pct, usd } from "../format";
import { useApi } from "../state";

export function ModelsPage() {
  const models = useApi<ModelRow[]>("/models");
  const ts = useApi<{ points: SeriesPoint[] }>("/timeseries");
  const rows = models.data ?? [];
  const total = rows.reduce((s, m) => s + m.cost_usd, 0);

  return (
    <div className="page">
      <div className="page-head">
        <h1>Models & cost</h1>
        <p>Each call is priced when it happens, with its own model's price, and stored on the span.</p>
      </div>
      {models.error && <ErrorBox error={models.error} />}
      <div className="grid g-2-1">
        <Card title="Spend over time">{ts.data ? <CostChart points={ts.data.points} /> : <Loading height={220} />}</Card>
        <Card title="Spend by model" sub={usd(total)}>
          {!models.data ? <Loading /> : rows.length ? (
            <HBar data={rows as unknown as Record<string, unknown>[]} dataKey="cost_usd" nameKey="model" fmt={usd} color="var(--k-llm)" />
          ) : <Empty>No model calls.</Empty>}
        </Card>
      </div>
      <Card title="Models">
        {!models.data ? <Loading /> : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Model</th><th>Used by</th><th className="num">Calls</th><th className="num">Errors</th>
                  <th className="num">Input tok</th><th className="num">Output tok</th><th className="num">Spend</th>
                  <th className="num">Share</th><th className="num">Per call</th><th className="num">p50</th>
                  <th className="num">p95</th><th className="num" title="Output tokens per second of model time">tok/s</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((m) => (
                  <tr key={m.model}>
                    <td><b className="mono">{m.model}</b><div className="faint small">{m.provider}</div></td>
                    <td className="small muted">{m.services.join(", ")}</td>
                    <td className="num">{compact(m.calls)}</td>
                    <td className="num" style={{ color: m.error_rate > 2 ? "var(--err)" : undefined }}>{pct(m.error_rate)}</td>
                    <td className="num">{compact(m.input_tokens)}</td>
                    <td className="num">{compact(m.output_tokens)}</td>
                    <td className="num">{usd(m.cost_usd)}</td>
                    <td className="num">{total ? pct((100 * m.cost_usd) / total, 0) : "–"}</td>
                    <td className="num">{usd(m.cost_per_call)}</td>
                    <td className="num">{ms(m.p50_ms)}</td>
                    <td className="num">{ms(m.p95_ms)}</td>
                    <td className="num">{m.output_tokens_per_s}</td>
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
