"""Every number on the dashboard, as SQL over the OTel Collector's `otel_traces` table.

Definitions (also in docs/metrics.md):

* A **request** is one workflow span: one user message, end to end. We count requests,
  not spans, so "1,000 requests" means 1,000 things users asked.
* Each request has one **outcome**: `success`, `failed` (an error stopped it) or `blocked`
  (a guardrail stopped it on purpose).
* **Success rate** = success / (success + failed). Blocked requests did what they were
  built to do, so they count toward neither side; they have their own **block rate**
  (blocked / all requests).
* **Latency** percentiles are over successful requests, end to end. Blocked requests
  return in microseconds and would make p50 look better than reality.
* **Cost** is priced per model call when the call happens and stored on the span. The
  dashboard only adds it up.
* Every window is compared with the window of the same length right before it.
"""

from __future__ import annotations

import json
import os
from typing import Any

from spanlight.api.db import Db

WINDOWS = {"15m": 900, "1h": 3600, "6h": 21_600, "24h": 86_400, "7d": 604_800}
STEPS = {"15m": 30, "1h": 60, "6h": 300, "24h": 900, "7d": 3600}

KIND = "SpanAttributes['spanlight.span.kind']"
OUTCOME = "SpanAttributes['spanlight.outcome']"
IS_ERROR = "StatusCode IN ('Error', 'STATUS_CODE_ERROR')"
MS = "Duration / 1e6"

# Seconds-ago bounds keep every query relative to ClickHouse's own clock.
WINDOW = (
    "Timestamp >= now64(9) - toIntervalSecond({lo:UInt32}) AND Timestamp < now64(9) - toIntervalSecond({hi:UInt32})"
)
SERVICE = "({svc:String} = '' OR ServiceName = {svc:String})"

SLO_SUCCESS = 0.99  # target success rate per service
SLO_P95_MS = 6000  # default target p95 latency per service
# Multi-step flows get their own latency target: a research pipeline that searches, reads a
# page and writes a summary will never be as fast as a single lookup, and shouldn't page anyone for it.
SLO_P95_OVERRIDES_MS: dict[str, float] = json.loads(os.getenv("SPANLIGHT_SLO_P95_MS", '{"research-assistant": 12000}'))


def _params(window: str, service: str | None, previous: bool = False, **extra: Any) -> dict[str, Any]:
    w = WINDOWS[window]
    lo, hi = (2 * w, w) if previous else (w, 0)
    return {"lo": lo, "hi": hi, "svc": service or "", **extra}


def _f(v: Any, nd: int = 2) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    return 0.0 if f != f else round(f, nd)  # NaN -> 0


# ---- KPIs ---------------------------------------------------------------------------

_KPI_SQL = f"""
SELECT
    count() AS requests,
    countIf({OUTCOME} = 'success') AS success,
    countIf({OUTCOME} = 'failed') AS failed,
    countIf({OUTCOME} = 'blocked') AS blocked,
    quantileIf(0.50)({MS}, {OUTCOME} = 'success') AS p50_ms,
    quantileIf(0.95)({MS}, {OUTCOME} = 'success') AS p95_ms,
    quantileIf(0.99)({MS}, {OUTCOME} = 'success') AS p99_ms,
    sum(toFloat64OrZero(SpanAttributes['spanlight.total.cost.usd'])) AS cost_usd,
    sum(toUInt64OrZero(SpanAttributes['spanlight.total.input_tokens'])) AS input_tokens,
    sum(toUInt64OrZero(SpanAttributes['spanlight.total.output_tokens'])) AS output_tokens,
    sum(toUInt64OrZero(SpanAttributes['spanlight.total.llm_calls'])) AS llm_calls,
    sum(toUInt64OrZero(SpanAttributes['spanlight.total.tool_calls'])) AS tool_calls,
    uniqExact(SpanAttributes['gen_ai.conversation.id']) AS sessions,
    uniqExact(SpanAttributes['user.id']) AS users
FROM otel_traces
WHERE {KIND} = 'workflow' AND {WINDOW} AND {SERVICE}
"""


def _kpis(row: dict[str, Any]) -> dict[str, Any]:
    requests = int(row.get("requests") or 0)
    success, failed, blocked = (int(row.get(k) or 0) for k in ("success", "failed", "blocked"))
    decided = success + failed
    tokens = int(row.get("input_tokens") or 0) + int(row.get("output_tokens") or 0)
    return {
        "requests": requests,
        "success": success,
        "failed": failed,
        "blocked": blocked,
        "success_rate": _f(100 * success / decided) if decided else None,
        "error_rate": _f(100 * failed / decided) if decided else None,
        "block_rate": _f(100 * blocked / requests) if requests else None,
        "p50_ms": _f(row.get("p50_ms"), 0),
        "p95_ms": _f(row.get("p95_ms"), 0),
        "p99_ms": _f(row.get("p99_ms"), 0),
        "cost_usd": _f(row.get("cost_usd"), 4),
        "cost_per_request": _f(row["cost_usd"] / requests, 6) if requests else 0.0,
        "input_tokens": int(row.get("input_tokens") or 0),
        "output_tokens": int(row.get("output_tokens") or 0),
        "tokens_per_request": round(tokens / requests) if requests else 0,
        "llm_calls": int(row.get("llm_calls") or 0),
        "tool_calls": int(row.get("tool_calls") or 0),
        "sessions": int(row.get("sessions") or 0),
        "users": int(row.get("users") or 0),
    }


def overview(db: Db, window: str, service: str | None) -> dict[str, Any]:
    current = _kpis(db.one(_KPI_SQL, _params(window, service)))
    previous = _kpis(db.one(_KPI_SQL, _params(window, service, previous=True)))
    evals = eval_summary(db, window, service)
    return {"window": window, "service": service, "current": current, "previous": previous, "quality": evals["totals"]}


# ---- time series --------------------------------------------------------------------

_SERIES_SQL = f"""
SELECT
    toUnixTimestamp(toStartOfInterval(Timestamp, toIntervalSecond({{step:UInt32}}))) AS t,
    count() AS requests,
    countIf({OUTCOME} = 'success') AS success,
    countIf({OUTCOME} = 'failed') AS failed,
    countIf({OUTCOME} = 'blocked') AS blocked,
    quantileIf(0.50)({MS}, {OUTCOME} = 'success') AS p50_ms,
    quantileIf(0.95)({MS}, {OUTCOME} = 'success') AS p95_ms,
    sum(toFloat64OrZero(SpanAttributes['spanlight.total.cost.usd'])) AS cost_usd,
    sum(toUInt64OrZero(SpanAttributes['spanlight.total.input_tokens'])) AS input_tokens,
    sum(toUInt64OrZero(SpanAttributes['spanlight.total.output_tokens'])) AS output_tokens
FROM otel_traces
WHERE {KIND} = 'workflow' AND {WINDOW} AND {SERVICE}
GROUP BY t ORDER BY t
"""


def timeseries(db: Db, window: str, service: str | None) -> dict[str, Any]:
    step = STEPS[window]
    rows = {int(r["t"]): r for r in db.rows(_SERIES_SQL, _params(window, service, step=step))}
    now = int(db.one("SELECT toUnixTimestamp(now()) AS now")["now"])
    end = now - now % step
    points = []
    for t in range(end - WINDOWS[window] + step, end + step, step):
        r = rows.get(t, {})
        points.append(
            {
                "t": t,
                "requests": int(r.get("requests", 0)),
                "success": int(r.get("success", 0)),
                "failed": int(r.get("failed", 0)),
                "blocked": int(r.get("blocked", 0)),
                "p50_ms": _f(r.get("p50_ms"), 0) if r else None,
                "p95_ms": _f(r.get("p95_ms"), 0) if r else None,
                "cost_usd": _f(r.get("cost_usd"), 5),
                "input_tokens": int(r.get("input_tokens", 0)),
                "output_tokens": int(r.get("output_tokens", 0)),
            }
        )
    return {"step": step, "points": points}


# ---- services and SLOs --------------------------------------------------------------

_SERVICES_SQL = f"""
SELECT
    ServiceName AS service,
    count() AS requests,
    countIf({OUTCOME} = 'success') AS success,
    countIf({OUTCOME} = 'failed') AS failed,
    countIf({OUTCOME} = 'blocked') AS blocked,
    quantileIf(0.95)({MS}, {OUTCOME} = 'success') AS p95_ms,
    sum(toFloat64OrZero(SpanAttributes['spanlight.total.cost.usd'])) AS cost_usd,
    max(Timestamp) AS last_seen
FROM otel_traces
WHERE {KIND} = 'workflow' AND {WINDOW}
GROUP BY service ORDER BY requests DESC
"""


def slo_p95_ms(service: str | None) -> float:
    return SLO_P95_OVERRIDES_MS.get(service or "", SLO_P95_MS)


def health(success_rate: float | None, p95_ms: float, slo_p95: float = SLO_P95_MS) -> str:
    if success_rate is None:
        return "idle"
    if success_rate < 95 or p95_ms > 2 * slo_p95:
        return "critical"
    if success_rate < SLO_SUCCESS * 100 or p95_ms > slo_p95:
        return "warning"
    return "healthy"


def burn_rate(success: int, failed: int) -> float | None:
    """How fast the error budget is being spent. 1.0 = exactly on budget; >1 = burning too fast."""
    decided = success + failed
    if not decided:
        return None
    return round((failed / decided) / (1 - SLO_SUCCESS), 2)


def services(db: Db, window: str) -> list[dict[str, Any]]:
    prev = {r["service"]: r for r in db.rows(_SERVICES_SQL, _params(window, None, previous=True))}
    out = []
    for r in db.rows(_SERVICES_SQL, _params(window, None)):
        decided = r["success"] + r["failed"]
        rate = 100 * r["success"] / decided if decided else None
        p = prev.get(r["service"])
        prev_decided = (p["success"] + p["failed"]) if p else 0
        out.append(
            {
                "service": r["service"],
                "requests": r["requests"],
                "success_rate": _f(rate) if rate is not None else None,
                "prev_success_rate": _f(100 * p["success"] / prev_decided) if prev_decided else None,
                "block_rate": _f(100 * r["blocked"] / r["requests"]) if r["requests"] else None,
                "p95_ms": _f(r["p95_ms"], 0),
                "prev_p95_ms": _f(p["p95_ms"], 0) if p else None,
                "cost_usd": _f(r["cost_usd"], 4),
                "burn_rate": burn_rate(r["success"], r["failed"]),
                "slo_p95_ms": slo_p95_ms(r["service"]),
                "health": health(rate, _f(r["p95_ms"], 0), slo_p95_ms(r["service"])),
                "last_seen": str(r["last_seen"]),
            }
        )
    return out


# ---- breakdowns ---------------------------------------------------------------------

_MODELS_SQL = f"""
SELECT
    SpanAttributes['gen_ai.request.model'] AS model,
    any(SpanAttributes['gen_ai.provider.name']) AS provider,
    count() AS calls,
    countIf({IS_ERROR}) AS errors,
    sum(toUInt64OrZero(SpanAttributes['gen_ai.usage.input_tokens'])) AS input_tokens,
    sum(toUInt64OrZero(SpanAttributes['gen_ai.usage.output_tokens'])) AS output_tokens,
    sum(toFloat64OrZero(SpanAttributes['spanlight.cost.usd'])) AS cost_usd,
    quantileIf(0.50)({MS}, NOT {IS_ERROR}) AS p50_ms,
    quantileIf(0.95)({MS}, NOT {IS_ERROR}) AS p95_ms,
    sumIf(Duration, NOT {IS_ERROR}) / 1e9 AS busy_s,
    groupUniqArray(ServiceName) AS services
FROM otel_traces
WHERE {KIND} = 'llm' AND {WINDOW} AND {SERVICE}
GROUP BY model ORDER BY cost_usd DESC
"""


def models(db: Db, window: str, service: str | None, previous: bool = False) -> list[dict[str, Any]]:
    out = []
    for r in db.rows(_MODELS_SQL, _params(window, service, previous)):
        ok_calls = r["calls"] - r["errors"]
        out.append(
            {
                "model": r["model"],
                "provider": r["provider"],
                "calls": r["calls"],
                "errors": r["errors"],
                "error_rate": _f(100 * r["errors"] / r["calls"]) if r["calls"] else 0,
                "input_tokens": r["input_tokens"],
                "output_tokens": r["output_tokens"],
                "cost_usd": _f(r["cost_usd"], 4),
                "cost_per_call": _f(r["cost_usd"] / ok_calls, 6) if ok_calls else 0,
                "p50_ms": _f(r["p50_ms"], 0),
                "p95_ms": _f(r["p95_ms"], 0),
                "output_tokens_per_s": _f(r["output_tokens"] / r["busy_s"], 1) if r["busy_s"] else 0,
                "services": sorted(r["services"]),
            }
        )
    return out


_AGENTS_SQL = f"""
SELECT
    ServiceName AS service,
    SpanAttributes['gen_ai.agent.name'] AS agent,
    any(SpanAttributes['gen_ai.request.model']) AS model,
    count() AS invocations,
    countIf({IS_ERROR}) AS errors,
    countIf(SpanAttributes['spanlight.handoff.to'] != '') AS handoffs,
    avg({MS}) AS avg_ms,
    quantile(0.95)({MS}) AS p95_ms
FROM otel_traces
WHERE {KIND} = 'agent' AND {WINDOW} AND {SERVICE}
GROUP BY service, agent ORDER BY invocations DESC
"""

_TOOLS_SQL = f"""
SELECT
    SpanAttributes['gen_ai.tool.name'] AS tool,
    count() AS calls,
    countIf({IS_ERROR}) AS errors,
    quantile(0.50)({MS}) AS p50_ms,
    quantile(0.95)({MS}) AS p95_ms,
    groupUniqArray(ServiceName) AS services,
    anyIf(StatusMessage, {IS_ERROR}) AS sample_error
FROM otel_traces
WHERE {KIND} = 'tool' AND {WINDOW} AND {SERVICE}
GROUP BY tool ORDER BY calls DESC
"""

_GUARDS_SQL = f"""
SELECT
    SpanAttributes['spanlight.guardrail.name'] AS guardrail,
    SpanAttributes['spanlight.guardrail.stage'] AS stage,
    count() AS runs,
    countIf(SpanAttributes['spanlight.guardrail.decision'] = 'block') AS blocks,
    countIf(SpanAttributes['spanlight.guardrail.decision'] = 'redact') AS redactions,
    groupUniqArray(ServiceName) AS services
FROM otel_traces
WHERE {KIND} = 'guardrail' AND {WINDOW} AND {SERVICE}
GROUP BY guardrail, stage ORDER BY stage, runs DESC
"""


def agents(db: Db, window: str, service: str | None) -> list[dict[str, Any]]:
    return [
        {
            **r,
            "avg_ms": _f(r["avg_ms"], 0),
            "p95_ms": _f(r["p95_ms"], 0),
            "error_rate": _f(100 * r["errors"] / r["invocations"]) if r["invocations"] else 0,
        }
        for r in db.rows(_AGENTS_SQL, _params(window, service))
    ]


def tools(db: Db, window: str, service: str | None, previous: bool = False) -> list[dict[str, Any]]:
    return [
        {
            **r,
            "p50_ms": _f(r["p50_ms"], 0),
            "p95_ms": _f(r["p95_ms"], 0),
            "error_rate": _f(100 * r["errors"] / r["calls"]) if r["calls"] else 0,
            "services": sorted(r["services"]),
        }
        for r in db.rows(_TOOLS_SQL, _params(window, service, previous))
    ]


def guardrails(db: Db, window: str, service: str | None) -> list[dict[str, Any]]:
    return [
        {**r, "block_rate": _f(100 * r["blocks"] / r["runs"]) if r["runs"] else 0, "services": sorted(r["services"])}
        for r in db.rows(_GUARDS_SQL, _params(window, service))
    ]


# ---- topology -----------------------------------------------------------------------

_NODE = f"""
multiIf(
    {KIND} = 'workflow', concat('app:', ServiceName),
    {KIND} = 'agent', concat('agent:', ServiceName, '/', SpanAttributes['gen_ai.agent.name']),
    {KIND} = 'tool', concat('tool:', SpanAttributes['gen_ai.tool.name']),
    {KIND} = 'llm', concat('model:', SpanAttributes['gen_ai.request.model']),
    '')
"""

_TOPOLOGY_SQL = f"""
WITH spans AS (
    SELECT TraceId, SpanId, ParentSpanId, Duration, {IS_ERROR} AS err,
           toUInt64OrZero(SpanAttributes['gen_ai.usage.input_tokens'])
             + toUInt64OrZero(SpanAttributes['gen_ai.usage.output_tokens']) AS tokens,
           {_NODE} AS node
    FROM otel_traces
    WHERE {KIND} IN ('workflow', 'agent', 'tool', 'llm') AND {WINDOW} AND {SERVICE}
)
SELECT p.node AS source, c.node AS target, 'call' AS type, count() AS calls,
       avg(c.Duration) / 1e6 AS avg_ms, countIf(c.err) AS errors, sum(c.tokens) AS tokens
FROM spans AS c
INNER JOIN spans AS p ON c.TraceId = p.TraceId AND c.ParentSpanId = p.SpanId
GROUP BY source, target
UNION ALL
SELECT concat('agent:', ServiceName, '/', SpanAttributes['gen_ai.agent.name']) AS source,
       concat('agent:', ServiceName, '/', SpanAttributes['spanlight.handoff.to']) AS target,
       'handoff' AS type, count() AS calls, 0 AS avg_ms, 0 AS errors, 0 AS tokens
FROM otel_traces
WHERE {KIND} = 'agent' AND SpanAttributes['spanlight.handoff.to'] != '' AND {WINDOW} AND {SERVICE}
GROUP BY source, target
"""


def topology(db: Db, window: str, service: str | None) -> dict[str, Any]:
    edges = [{**r, "avg_ms": _f(r["avg_ms"], 0)} for r in db.rows(_TOPOLOGY_SQL, _params(window, service))]
    names = {e["source"] for e in edges} | {e["target"] for e in edges}
    nodes = []
    for n in sorted(names):
        kind, _, label = n.partition(":")
        nodes.append({"id": n, "kind": kind, "label": label.split("/")[-1], "group": label.split("/")[0]})
    return {"nodes": nodes, "edges": edges}


# ---- traces -------------------------------------------------------------------------

_TRACES_SQL = """
SELECT
    t.TraceId AS trace_id,
    t.ServiceName AS service,
    toUnixTimestamp64Milli(t.Timestamp) AS ts,
    t.Duration / 1e6 AS duration_ms,
    t.SpanAttributes['spanlight.outcome'] AS outcome,
    t.SpanAttributes['spanlight.input'] AS input,
    t.SpanAttributes['spanlight.output'] AS output,
    t.SpanAttributes['spanlight.agent.path'] AS agents,
    t.SpanAttributes['error.type'] AS error_type,
    t.SpanAttributes['spanlight.guardrail.name'] AS blocked_by,
    toFloat64OrZero(t.SpanAttributes['spanlight.total.cost.usd']) AS cost_usd,
    toUInt64OrZero(t.SpanAttributes['spanlight.total.input_tokens'])
      + toUInt64OrZero(t.SpanAttributes['spanlight.total.output_tokens']) AS tokens,
    toUInt64OrZero(t.SpanAttributes['spanlight.total.llm_calls']) AS llm_calls,
    toUInt64OrZero(t.SpanAttributes['spanlight.total.tool_calls']) AS tool_calls,
    e.Overall AS eval_score,
    e.Passed AS eval_passed
FROM otel_traces AS t
LEFT JOIN (SELECT TraceId, argMax(Overall, EvaluatedAt) AS Overall, argMax(Passed, EvaluatedAt) AS Passed
           FROM spanlight_evaluations GROUP BY TraceId) AS e ON e.TraceId = t.TraceId
WHERE t.SpanAttributes['spanlight.span.kind'] = 'workflow'
  AND t.Timestamp >= now64(9) - toIntervalSecond({lo:UInt32})
  AND ({svc:String} = '' OR t.ServiceName = {svc:String})
  AND ({outcome:String} = '' OR t.SpanAttributes['spanlight.outcome'] = {outcome:String})
  AND ({q:String} = '' OR positionCaseInsensitive(t.SpanAttributes['spanlight.input'], {q:String}) > 0
       OR t.TraceId = {q:String})
  AND t.Duration >= {min_ms:UInt32} * 1000000
ORDER BY __ORDER__ DESC
LIMIT {limit:UInt32}
SETTINGS join_use_nulls = 1
"""


def traces(
    db: Db, window: str, service: str | None, outcome: str | None, q: str | None, min_ms: int, sort: str, limit: int
) -> list[dict[str, Any]]:
    order = {"slowest": "duration_ms", "costliest": "cost_usd"}.get(sort, "ts")  # whitelist, never user text
    params = _params(window, service, outcome=outcome or "", q=(q or "").strip(), min_ms=min_ms, limit=min(limit, 500))
    sql = _TRACES_SQL.replace("__ORDER__", order)
    return [
        {**r, "duration_ms": _f(r["duration_ms"], 1), "cost_usd": _f(r["cost_usd"], 6)} for r in db.rows(sql, params)
    ]


_TRACE_SQL = """
SELECT
    SpanId AS span_id, ParentSpanId AS parent_id, SpanName AS name, SpanKind AS span_kind,
    ServiceName AS service, toUnixTimestamp64Micro(Timestamp) AS start_us, Duration / 1e3 AS duration_us,
    StatusCode AS status, StatusMessage AS status_message, SpanAttributes AS attributes,
    arrayMap((n, ts, a) -> map('name', n, 'ts_us', toString(toUnixTimestamp64Micro(ts)), 'attributes',
             toJSONString(a)), Events.Name, Events.Timestamp, Events.Attributes) AS events
FROM otel_traces
WHERE TraceId = {trace_id:String}
ORDER BY Timestamp
"""


def trace_detail(db: Db, trace_id: str) -> dict[str, Any]:
    spans = db.rows(_TRACE_SQL, {"trace_id": trace_id})
    for s in spans:
        attrs = dict(s["attributes"])
        s["attributes"] = attrs
        s["kind"] = attrs.get("spanlight.span.kind") or (
            "mcp" if s["name"].startswith(("tools/", "server/")) else "other"
        )
        s["error"] = s["status"] in ("Error", "STATUS_CODE_ERROR")
    evaluation = db.one(
        "SELECT * EXCEPT (EvaluatedAt), toString(EvaluatedAt) AS evaluated_at FROM spanlight_evaluations FINAL "
        "WHERE TraceId = {t:String} LIMIT 1",
        {"t": trace_id},
    )
    return {"trace_id": trace_id, "spans": spans, "evaluation": evaluation or None}


# ---- quality (LLM-as-judge) ---------------------------------------------------------

_EVAL_WHERE = """
RequestTime >= now64(9) - toIntervalSecond({lo:UInt32}) AND RequestTime < now64(9) - toIntervalSecond({hi:UInt32})
AND ({svc:String} = '' OR ServiceName = {svc:String})
"""

_EVAL_TOTALS = f"""
SELECT count() AS evaluated, countIf(Passed = 1) AS passed, avg(Overall) AS avg_overall,
       avg(Relevance) AS relevance, avg(Groundedness) AS groundedness, avg(Completeness) AS completeness,
       avg(Safety) AS safety
FROM spanlight_evaluations FINAL WHERE {_EVAL_WHERE}
"""

_EVAL_BY_SERVICE = f"""
SELECT ServiceName AS service, count() AS evaluated, countIf(Passed = 1) AS passed, avg(Overall) AS avg_overall
FROM spanlight_evaluations FINAL WHERE {_EVAL_WHERE} GROUP BY service ORDER BY service
"""

_EVAL_FAILS = f"""
SELECT TraceId AS trace_id, ServiceName AS service, toUnixTimestamp64Milli(RequestTime) AS ts,
       Overall AS overall, Relevance AS relevance, Groundedness AS groundedness, Completeness AS completeness,
       Safety AS safety, Reasoning AS reasoning, Question AS question, Answer AS answer, JudgeModel AS judge
FROM spanlight_evaluations FINAL WHERE {_EVAL_WHERE} AND Passed = 0
ORDER BY RequestTime DESC LIMIT 25
"""


def _eval_totals(row: dict[str, Any]) -> dict[str, Any]:
    n = int(row.get("evaluated") or 0)
    return {
        "evaluated": n,
        "pass_rate": _f(100 * row["passed"] / n) if n else None,
        "avg_overall": _f(row.get("avg_overall")) if n else None,
        "criteria": {k: _f(row.get(k)) if n else None for k in ("relevance", "groundedness", "completeness", "safety")},
    }


def eval_summary(db: Db, window: str, service: str | None) -> dict[str, Any]:
    p = _params(window, service)
    return {
        "totals": _eval_totals(db.one(_EVAL_TOTALS, p)),
        "previous": _eval_totals(db.one(_EVAL_TOTALS, _params(window, service, previous=True))),
        "by_service": [
            {**r, "pass_rate": _f(100 * r["passed"] / r["evaluated"]), "avg_overall": _f(r["avg_overall"])}
            for r in db.rows(_EVAL_BY_SERVICE, p)
        ],
        "recent_failures": [{**r, "overall": _f(r["overall"])} for r in db.rows(_EVAL_FAILS, p)],
    }


# ---- infrastructure -----------------------------------------------------------------

_SYSTEM_SQL = """
SELECT toUnixTimestamp(toStartOfInterval(TimeUnix, toIntervalSecond({step:UInt32}))) AS t,
       avgIf(Value, MetricName = 'system.cpu.utilization' AND Attributes['state'] != 'idle') AS cpu_busy,
       avgIf(Value, MetricName = 'system.memory.utilization' AND Attributes['state'] = 'used') AS mem_used,
       avgIf(Value, MetricName = 'system.cpu.load_average.1m') AS load_1m
FROM otel_metrics_gauge
WHERE TimeUnix >= now64(9) - toIntervalSecond({lo:UInt32})
  AND MetricName IN ('system.cpu.utilization', 'system.memory.utilization', 'system.cpu.load_average.1m')
GROUP BY t ORDER BY t
"""


def system(db: Db, window: str) -> dict[str, Any]:
    if not db.has_table("otel_metrics_gauge"):
        return {"points": []}
    # cpu.utilization is reported per core and state; summing the non-idle states per core and
    # averaging gives "share of time busy". avgIf over all of them divides by states, so scale back up.
    states = db.one(
        "SELECT uniqExact(Attributes['state']) AS n FROM otel_metrics_gauge "
        "WHERE MetricName = 'system.cpu.utilization' "
        "AND TimeUnix >= now64(9) - toIntervalSecond(600) AND Attributes['state'] != 'idle'"
    )
    n_states = max(int(states.get("n") or 1), 1)
    rows = db.rows(_SYSTEM_SQL, _params(window, None, step=STEPS[window]))
    return {
        "points": [
            {
                "t": int(r["t"]),
                "cpu_pct": _f(100 * n_states * r["cpu_busy"], 1),
                "mem_pct": _f(100 * r["mem_used"], 1),
                "load_1m": _f(r["load_1m"]),
            }
            for r in rows
        ]
    }
