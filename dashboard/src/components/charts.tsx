import type { ReactNode } from "react";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import type { SeriesPoint, SystemPoint } from "../api";
import { axisTime, compact, ms, usd, WINDOW_SECONDS } from "../format";
import { useFilters } from "../state";

type Fmt = (v: number) => string;

function Tip({ active, payload, label, fmt, windowSec }: {
  active?: boolean; payload?: { name: string; value: number; color: string }[]; label?: number; fmt: Fmt; windowSec: number;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="tt">
      <div className="muted" style={{ marginBottom: 4 }}>{label ? axisTime(label, windowSec) : ""}</div>
      {payload.map((p) => (
        <div className="row" key={p.name}>
          <span style={{ color: p.color }}>{p.name}</span>
          <b>{p.value == null ? "–" : fmt(p.value)}</b>
        </div>
      ))}
    </div>
  );
}

function Frame({ height = 220, children }: { height?: number; children: ReactNode }) {
  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer>{children as React.ReactElement}</ResponsiveContainer>
    </div>
  );
}

function useAxis() {
  const { window } = useFilters();
  const windowSec = WINDOW_SECONDS[window];
  return {
    windowSec,
    x: (
      <XAxis dataKey="t" tickFormatter={(t) => axisTime(t, windowSec)} minTickGap={40} tickLine={false} axisLine={false} />
    ),
  };
}

export function RequestsChart({ points }: { points: SeriesPoint[] }) {
  const { x, windowSec } = useAxis();
  return (
    <Frame>
      <BarChart data={points} barCategoryGap={1}>
        <CartesianGrid vertical={false} />
        {x}
        <YAxis width={40} tickLine={false} axisLine={false} allowDecimals={false} />
        <Tooltip content={<Tip fmt={compact} windowSec={windowSec} />} cursor={{ fill: "var(--grid)" }} />
        <Legend iconType="square" iconSize={9} wrapperStyle={{ fontSize: 12 }} />
        <Bar dataKey="success" name="success" stackId="a" fill="var(--ok)" isAnimationActive={false} />
        <Bar dataKey="blocked" name="blocked" stackId="a" fill="var(--block)" isAnimationActive={false} />
        <Bar dataKey="failed" name="failed" stackId="a" fill="var(--err)" isAnimationActive={false} />
      </BarChart>
    </Frame>
  );
}

export function LatencyChart({ points }: { points: SeriesPoint[] }) {
  const { x, windowSec } = useAxis();
  return (
    <Frame>
      <LineChart data={points}>
        <CartesianGrid vertical={false} />
        {x}
        <YAxis width={52} tickLine={false} axisLine={false} tickFormatter={(v) => ms(v)} />
        <Tooltip content={<Tip fmt={ms} windowSec={windowSec} />} />
        <Legend iconType="plainline" wrapperStyle={{ fontSize: 12 }} />
        <Line dataKey="p50_ms" name="p50" stroke="var(--accent)" dot={false} strokeWidth={2} connectNulls isAnimationActive={false} />
        <Line dataKey="p95_ms" name="p95" stroke="var(--warn)" dot={false} strokeWidth={2} connectNulls isAnimationActive={false} />
      </LineChart>
    </Frame>
  );
}

export function CostChart({ points }: { points: SeriesPoint[] }) {
  const { x, windowSec } = useAxis();
  return (
    <Frame>
      <AreaChart data={points}>
        <CartesianGrid vertical={false} />
        {x}
        <YAxis width={60} tickLine={false} axisLine={false} tickFormatter={(v) => usd(v)} />
        <Tooltip content={<Tip fmt={usd} windowSec={windowSec} />} />
        <Area dataKey="cost_usd" name="cost" stroke="var(--k-llm)" fill="var(--k-llm)" fillOpacity={0.18} strokeWidth={2} isAnimationActive={false} />
      </AreaChart>
    </Frame>
  );
}

export function TokensChart({ points }: { points: SeriesPoint[] }) {
  const { x, windowSec } = useAxis();
  return (
    <Frame>
      <AreaChart data={points}>
        <CartesianGrid vertical={false} />
        {x}
        <YAxis width={48} tickLine={false} axisLine={false} tickFormatter={compact} />
        <Tooltip content={<Tip fmt={compact} windowSec={windowSec} />} />
        <Legend iconType="square" iconSize={9} wrapperStyle={{ fontSize: 12 }} />
        <Area dataKey="input_tokens" name="input" stackId="t" stroke="var(--accent)" fill="var(--accent)" fillOpacity={0.2} isAnimationActive={false} />
        <Area dataKey="output_tokens" name="output" stackId="t" stroke="var(--k-agent)" fill="var(--k-agent)" fillOpacity={0.25} isAnimationActive={false} />
      </AreaChart>
    </Frame>
  );
}

export function SystemChart({ points }: { points: SystemPoint[] }) {
  const { x, windowSec } = useAxis();
  return (
    <Frame height={260}>
      <LineChart data={points}>
        <CartesianGrid vertical={false} />
        {x}
        <YAxis width={44} domain={[0, 100]} tickLine={false} axisLine={false} tickFormatter={(v) => `${v}%`} />
        <Tooltip content={<Tip fmt={(v) => `${v.toFixed(1)}%`} windowSec={windowSec} />} />
        <Legend iconType="plainline" wrapperStyle={{ fontSize: 12 }} />
        <Line dataKey="cpu_pct" name="CPU busy" stroke="var(--accent)" dot={false} strokeWidth={2} isAnimationActive={false} />
        <Line dataKey="mem_pct" name="memory used" stroke="var(--k-agent)" dot={false} strokeWidth={2} isAnimationActive={false} />
      </LineChart>
    </Frame>
  );
}

export function LoadChart({ points }: { points: SystemPoint[] }) {
  const { x, windowSec } = useAxis();
  return (
    <Frame height={260}>
      <AreaChart data={points}>
        <CartesianGrid vertical={false} />
        {x}
        <YAxis width={36} tickLine={false} axisLine={false} />
        <Tooltip content={<Tip fmt={(v) => v.toFixed(2)} windowSec={windowSec} />} />
        <Area dataKey="load_1m" name="load (1m)" stroke="var(--warn)" fill="var(--warn)" fillOpacity={0.18} strokeWidth={2} isAnimationActive={false} />
      </AreaChart>
    </Frame>
  );
}

export function HBar({ data, dataKey, nameKey, fmt, color }: {
  data: Record<string, unknown>[]; dataKey: string; nameKey: string; fmt: Fmt; color: string;
}) {
  return (
    <Frame height={Math.max(140, data.length * 34 + 30)}>
      <BarChart data={data} layout="vertical" margin={{ left: 8, right: 24 }}>
        <CartesianGrid horizontal={false} />
        <XAxis type="number" tickFormatter={fmt} tickLine={false} axisLine={false} />
        <YAxis type="category" dataKey={nameKey} width={130} tickLine={false} axisLine={false} />
        <Tooltip formatter={(v: number) => fmt(v)} cursor={{ fill: "var(--grid)" }}
          contentStyle={{ background: "var(--panel)", border: "1px solid var(--border)", borderRadius: 8 }} />
        <Bar dataKey={dataKey} fill={color} radius={[0, 4, 4, 0]} isAnimationActive={false} />
      </BarChart>
    </Frame>
  );
}
