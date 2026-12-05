import type { SystemPoint } from "../api";
import { LoadChart, SystemChart } from "../components/charts";
import { Card, Empty, ErrorBox, Kpi, Loading } from "../components/ui";
import { useApi } from "../state";

export function SystemPage() {
  const s = useApi<{ points: SystemPoint[] }>("/system", { service: undefined });
  const pts = s.data?.points ?? [];
  const last = pts[pts.length - 1];
  const avg = (k: keyof SystemPoint) => (pts.length ? pts.reduce((a, p) => a + (p[k] as number), 0) / pts.length : null);

  return (
    <div className="page">
      <div className="page-head">
        <h1>Infrastructure</h1>
        <p>Host metrics from the OpenTelemetry Collector's hostmetrics receiver.</p>
      </div>
      {s.error && <ErrorBox error={s.error} />}
      {!s.data && !s.error && <Loading height={300} />}
      {s.data && !pts.length && <Empty>No host metrics yet. They arrive every 15 s once the collector is running.</Empty>}
      {pts.length > 0 && (
        <>
          <div className="kpis">
            <Kpi label="CPU busy (now)" value={`${last.cpu_pct.toFixed(1)}%`} foot={<span>avg {avg("cpu_pct")?.toFixed(1)}%</span>} />
            <Kpi label="Memory used (now)" value={`${last.mem_pct.toFixed(1)}%`} foot={<span>avg {avg("mem_pct")?.toFixed(1)}%</span>} />
            <Kpi label="Load (1m)" value={last.load_1m.toFixed(2)} foot={<span>avg {avg("load_1m")?.toFixed(2)}</span>} />
          </div>
          <div className="grid g2">
            <Card title="CPU and memory"><SystemChart points={pts} /></Card>
            <Card title="Load average"><LoadChart points={pts} /></Card>
          </div>
        </>
      )}
    </div>
  );
}
