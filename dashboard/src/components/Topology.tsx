import { useMemo, useState } from "react";
import type { TopologyEdge, TopologyNode } from "../api";
import { compact, ms } from "../format";

const COLS: Record<string, number> = { app: 0, agent: 1, model: 2, tool: 2 };
const COLOR: Record<string, string> = {
  app: "var(--k-workflow)", agent: "var(--k-agent)", model: "var(--k-llm)", tool: "var(--k-tool)",
};
const NODE_W = 168;
const NODE_H = 42;
const GAP = 14;
const COL_X = [20, 330, 640];

/** Three columns: apps -> agents -> models and tools. Edge width follows call volume; red = has errors. */
export function Topology({ nodes, edges }: { nodes: TopologyNode[]; edges: TopologyEdge[] }) {
  const [hover, setHover] = useState<string | null>(null);

  const layout = useMemo(() => {
    const cols: TopologyNode[][] = [[], [], []];
    const order = (n: TopologyNode) => (n.kind === "model" ? 0 : 1);
    for (const n of [...nodes].sort((a, b) => order(a) - order(b) || a.id.localeCompare(b.id))) {
      cols[COLS[n.kind] ?? 2].push(n);
    }
    const height = Math.max(...cols.map((c) => c.length)) * (NODE_H + GAP) + 20;
    const pos = new Map<string, { x: number; y: number }>();
    cols.forEach((col, ci) => {
      const offset = (height - col.length * (NODE_H + GAP)) / 2;
      col.forEach((n, i) => pos.set(n.id, { x: COL_X[ci], y: offset + i * (NODE_H + GAP) }));
    });
    return { pos, height };
  }, [nodes]);

  const calls = new Map<string, number>();
  for (const e of edges) if (e.type === "call") calls.set(e.target, (calls.get(e.target) ?? 0) + e.calls);
  const maxCalls = Math.max(1, ...edges.map((e) => e.calls));
  const width = COL_X[2] + NODE_W + 20;

  return (
    <div className="table-wrap">
      <svg className="topo" viewBox={`0 0 ${width} ${layout.height}`} width="100%" style={{ minWidth: 640, maxHeight: 640 }}>
        <defs>
          <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M0 0L10 5L0 10z" fill="var(--k-agent)" />
          </marker>
        </defs>
        {edges.map((e, i) => {
          const a = layout.pos.get(e.source);
          const b = layout.pos.get(e.target);
          if (!a || !b) return null;
          const lit = hover === null || hover === e.source || hover === e.target;
          if (e.type === "handoff") {
            // Agent -> agent in the same column: loop out to the right side.
            const x = a.x + NODE_W;
            const y1 = a.y + NODE_H / 2;
            const y2 = b.y + NODE_H / 2;
            const bulge = 60 + Math.abs(y2 - y1) * 0.15;
            return (
              <g key={i} opacity={lit ? 1 : 0.15}>
                <path d={`M${x} ${y1} C${x + bulge} ${y1}, ${x + bulge} ${y2}, ${x + 2} ${y2}`} fill="none"
                  stroke="var(--k-agent)" strokeDasharray="5 4" strokeWidth={1.6} markerEnd="url(#arrow)" />
                <text x={x + bulge * 0.8} y={(y1 + y2) / 2} className="sub">handoff ×{compact(e.calls)}</text>
              </g>
            );
          }
          const x1 = a.x + NODE_W;
          const y1 = a.y + NODE_H / 2;
          const x2 = b.x;
          const y2 = b.y + NODE_H / 2;
          const mid = (x1 + x2) / 2;
          const w = 1 + 6 * Math.sqrt(e.calls / maxCalls);
          const errRate = e.calls ? e.errors / e.calls : 0;
          return (
            <g key={i} opacity={lit ? 1 : 0.12}>
              <path d={`M${x1} ${y1} C${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`} fill="none"
                stroke={errRate > 0.05 ? "var(--err)" : "var(--faint)"} strokeOpacity={0.7} strokeWidth={w}>
                <title>{`${e.source} → ${e.target}\n${e.calls} calls · avg ${ms(e.avg_ms)} · ${e.errors} errors · ${compact(e.tokens)} tokens`}</title>
              </path>
            </g>
          );
        })}
        {nodes.map((n) => {
          const p = layout.pos.get(n.id)!;
          return (
            <g key={n.id} transform={`translate(${p.x},${p.y})`} onMouseEnter={() => setHover(n.id)}
              onMouseLeave={() => setHover(null)} style={{ cursor: "default" }}>
              <rect width={NODE_W} height={NODE_H} rx={9} fill="var(--panel-2)" stroke={COLOR[n.kind]} strokeWidth={1.4} />
              <rect width={4} height={NODE_H - 16} x={8} y={8} rx={2} fill={COLOR[n.kind]} />
              <text x={20} y={18} fontWeight={600}>{n.label.length > 19 ? n.label.slice(0, 18) + "…" : n.label}</text>
              <text x={20} y={33} className="sub">
                {n.kind === "agent" ? `${n.group} · ` : `${n.kind} · `}
                {n.kind === "app" ? "entry" : `${compact(calls.get(n.id) ?? 0)} calls`}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
