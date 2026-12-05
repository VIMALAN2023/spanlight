export type Window = "15m" | "1h" | "6h" | "24h" | "7d";
export type Outcome = "success" | "failed" | "blocked";

export interface Kpis {
  requests: number;
  success: number;
  failed: number;
  blocked: number;
  success_rate: number | null;
  error_rate: number | null;
  block_rate: number | null;
  p50_ms: number;
  p95_ms: number;
  p99_ms: number;
  cost_usd: number;
  cost_per_request: number;
  input_tokens: number;
  output_tokens: number;
  tokens_per_request: number;
  llm_calls: number;
  tool_calls: number;
  sessions: number;
  users: number;
}

export interface QualityTotals {
  evaluated: number;
  pass_rate: number | null;
  avg_overall: number | null;
  criteria: Record<"relevance" | "groundedness" | "completeness" | "safety", number | null>;
}

export interface Overview {
  current: Kpis;
  previous: Kpis;
  quality: QualityTotals;
}

export interface SeriesPoint {
  t: number;
  requests: number;
  success: number;
  failed: number;
  blocked: number;
  p50_ms: number | null;
  p95_ms: number | null;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
}

export interface ServiceRow {
  service: string;
  requests: number;
  success_rate: number | null;
  prev_success_rate: number | null;
  block_rate: number | null;
  p95_ms: number;
  prev_p95_ms: number | null;
  cost_usd: number;
  burn_rate: number | null;
  slo_p95_ms: number;
  health: "healthy" | "warning" | "critical" | "idle";
  last_seen: string;
}

export interface ModelRow {
  model: string;
  provider: string;
  calls: number;
  errors: number;
  error_rate: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  cost_per_call: number;
  p50_ms: number;
  p95_ms: number;
  output_tokens_per_s: number;
  services: string[];
}

export interface AgentRow {
  service: string;
  agent: string;
  model: string;
  invocations: number;
  errors: number;
  error_rate: number;
  handoffs: number;
  avg_ms: number;
  p95_ms: number;
}

export interface ToolRow {
  tool: string;
  calls: number;
  errors: number;
  error_rate: number;
  p50_ms: number;
  p95_ms: number;
  services: string[];
  sample_error: string;
}

export interface GuardrailRow {
  guardrail: string;
  stage: "input" | "output";
  runs: number;
  blocks: number;
  redactions: number;
  block_rate: number;
  services: string[];
}

export interface TopologyNode {
  id: string;
  kind: "app" | "agent" | "tool" | "model";
  label: string;
  group: string;
}

export interface TopologyEdge {
  source: string;
  target: string;
  type: "call" | "handoff";
  calls: number;
  avg_ms: number;
  errors: number;
  tokens: number;
}

export interface TraceRow {
  trace_id: string;
  service: string;
  ts: number;
  duration_ms: number;
  outcome: Outcome;
  input: string;
  output: string;
  agents: string;
  error_type: string;
  blocked_by: string;
  cost_usd: number;
  tokens: number;
  llm_calls: number;
  tool_calls: number;
  eval_score: number | null;
  eval_passed: number | null;
}

export interface SpanEvent {
  name: string;
  ts_us: string;
  attributes: string;
}

export interface Span {
  span_id: string;
  parent_id: string;
  name: string;
  span_kind: string;
  service: string;
  start_us: number;
  duration_us: number;
  status: string;
  status_message: string;
  attributes: Record<string, string>;
  events: SpanEvent[];
  kind: string;
  error: boolean;
}

export interface Evaluation {
  TraceId: string;
  ServiceName: string;
  JudgeModel: string;
  Relevance: number;
  Groundedness: number;
  Completeness: number;
  Safety: number;
  Overall: number;
  Passed: number;
  Reasoning: string;
  evaluated_at: string;
}

export interface TraceDetail {
  trace_id: string;
  spans: Span[];
  evaluation: Evaluation | null;
}

export interface EvalFailure {
  trace_id: string;
  service: string;
  ts: number;
  overall: number;
  relevance: number;
  groundedness: number;
  completeness: number;
  safety: number;
  reasoning: string;
  question: string;
  answer: string;
  judge: string;
}

export interface Quality {
  totals: QualityTotals;
  previous: QualityTotals;
  by_service: { service: string; evaluated: number; passed: number; pass_rate: number; avg_overall: number }[];
  recent_failures: EvalFailure[];
}

export interface Finding {
  severity: "critical" | "warning" | "info";
  title: string;
  detail: string;
  suggestion: string;
  link: { page: string; [k: string]: string };
}

export interface Briefing {
  summary: string;
  generated_by: string;
  findings: Finding[];
}

export interface SystemPoint {
  t: number;
  cpu_pct: number;
  mem_pct: number;
  load_1m: number;
}

const BASE = import.meta.env.VITE_API_URL ?? "";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function get<T>(path: string, params: Record<string, string | number | undefined | null> = {}): Promise<T> {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  const url = `${BASE}/api${path}${qs.toString() ? `?${qs}` : ""}`;
  const res = await fetch(url);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}
