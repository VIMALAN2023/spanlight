import type { AgentRow, ToolRow, TopologyEdge, TopologyNode } from "../api";
import { Topology } from "../components/Topology";
import { Bar, Card, Empty, ErrorBox, Loading } from "../components/ui";
import { compact, ms, pct } from "../format";
import { useApi } from "../state";

export function AgentsPage() {
  const topo = useApi<{ nodes: TopologyNode[]; edges: TopologyEdge[] }>("/topology");
  const data = useApi<{ agents: AgentRow[]; tools: ToolRow[] }>("/agents");
  const maxP95 = Math.max(1, ...(data.data?.tools ?? []).map((t) => t.p95_ms));

  return (
    <div className="page">
      <div className="page-head">
        <h1>Agents & tools</h1>
        <p>Who calls whom, how often, and how fast. Built from parent/child spans, not from configuration.</p>
      </div>
      <Card title="Topology" sub="hover a node to isolate its edges · red edges have > 5% errors">
        {topo.error && <ErrorBox error={topo.error} />}
        {!topo.data && !topo.error && <Loading height={360} />}
        {topo.data && (topo.data.nodes.length ? <Topology {...topo.data} /> : <Empty>No traffic in this window.</Empty>)}
      </Card>
      {data.error && <ErrorBox error={data.error} />}
      <div className="grid g2">
        <Card title="Agents">
          {!data.data ? <Loading /> : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>Agent</th><th>Model</th><th className="num">Runs</th><th className="num">Handoffs</th>
                    <th className="num">Avg</th><th className="num">p95</th><th className="num">Errors</th></tr>
                </thead>
                <tbody>
                  {data.data.agents.map((a) => (
                    <tr key={a.service + a.agent}>
                      <td><b>{a.agent}</b><div className="faint small">{a.service}</div></td>
                      <td className="small mono">{a.model}</td>
                      <td className="num">{compact(a.invocations)}</td>
                      <td className="num">{compact(a.handoffs)}</td>
                      <td className="num">{ms(a.avg_ms)}</td>
                      <td className="num">{ms(a.p95_ms)}</td>
                      <td className="num" style={{ color: a.error_rate > 2 ? "var(--err)" : undefined }}>{pct(a.error_rate)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
        <Card title="MCP tools">
          {!data.data ? <Loading /> : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>Tool</th><th className="num">Calls</th><th className="num">p50</th><th>p95</th>
                    <th className="num">Errors</th></tr>
                </thead>
                <tbody>
                  {data.data.tools.map((t) => (
                    <tr key={t.tool} title={t.sample_error ? `e.g. ${t.sample_error}` : undefined}>
                      <td><b className="mono">{t.tool}</b><div className="faint small">{t.services.join(", ")}</div></td>
                      <td className="num">{compact(t.calls)}</td>
                      <td className="num">{ms(t.p50_ms)}</td>
                      <td style={{ minWidth: 130 }}>
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <Bar value={t.p95_ms} max={maxP95} color="var(--k-tool)" />
                          <span className="small">{ms(t.p95_ms)}</span>
                        </div>
                      </td>
                      <td className="num" style={{ color: t.error_rate > 2 ? "var(--err)" : undefined }}>
                        {pct(t.error_rate)}
                        {t.sample_error && <div className="faint small truncate" style={{ maxWidth: 160 }}>{t.sample_error}</div>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
