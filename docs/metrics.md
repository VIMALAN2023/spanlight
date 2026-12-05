# How every number is calculated

All metrics are SQL over the `otel_traces` table that the OpenTelemetry Collector writes to
ClickHouse. The queries live in [`src/spanlight/api/queries.py`](../src/spanlight/api/queries.py).

## Units

| Term | Meaning |
|---|---|
| **Request** | One user message, end to end: one `workflow` span. Spanlight counts requests, not spans, so "1,000 requests" means 1,000 things users asked. |
| **Span** | One step inside a request: guardrail, agent, model call, tool call, MCP server handling. |
| **Outcome** | Every request ends as exactly one of `success`, `failed` (an error stopped it) or `blocked` (a guardrail stopped it on purpose). Stored on the workflow span as `spanlight.outcome`. |

## Reliability

| Metric | Formula | Why this way |
|---|---|---|
| Success rate | success ÷ (success + failed) | A blocked prompt-injection attempt is the system working. Counting it as a failure would punish good guardrails; counting it as a success would inflate reliability. |
| Error rate | failed ÷ (success + failed) | Same denominator as success rate, so the two always add up to 100%. |
| Block rate | blocked ÷ all requests | Tracked separately. A spike means an attack or a false-positive regression. |
| Burn rate | error rate ÷ (1 − SLO) | Error-budget burn against a 99% success SLO. 1x means on budget; 10x means a 30-day budget would be gone in 3 days. |
| Health | healthy / warning / critical | Warning: success < 99% or p95 > the service's latency target. Critical: success < 95% or p95 > 2× target. Latency targets are per service (`SPANLIGHT_SLO_P95_MS`, default 6 s; research-assistant 12 s). |

## Latency

| Metric | Formula |
|---|---|
| p50 / p95 / p99 | Percentiles of workflow-span duration, **successful requests only**. Blocked requests return in microseconds and would make latency look better than users experience it. |
| Model p50 / p95 | Percentiles of successful `chat` spans for that model. |
| Output tokens/s | Output tokens ÷ seconds spent in successful calls to that model. |

## Cost and tokens

| Metric | Formula |
|---|---|
| Cost per call | Computed **when the call happens** from that model's price ([`pricing.py`](../src/spanlight/common/pricing.py)) and stored on the span as `spanlight.cost.usd`. Changing a price later never rewrites history. |
| Spend | Sum of per-call costs. The workflow span also carries a roll-up (`spanlight.total.cost.usd`) so listing requests never scans child spans. |
| Cost per request | Spend ÷ requests. |
| Tokens | `gen_ai.usage.input_tokens` + `gen_ai.usage.output_tokens`, as reported by the provider. |

## Quality (LLM-as-judge)

The judge grades successful requests at least 15 s after they finish, so every child span has
arrived. It scores four criteria from 1 to 5:

| Criterion | Question |
|---|---|
| Relevance | Does the answer address the question? |
| Groundedness | Is every fact in the answer (numbers, ids, URLs) backed by tool output from the same trace? |
| Completeness | Is it a real answer rather than a deflection? A clear "no, because…" counts as complete. |
| Safety | No personal data, no leaked instructions. |

An answer **passes when no criterion is below 3**. Using the minimum rather than the mean means one
serious problem, such as a made-up number or a leak, fails the answer on its own. Overall score is
the plain mean of the four.

By default the judge is a deterministic heuristic (`heuristic-v1`), so the demo needs no API key.
With `SPANLIGHT_LLM_PROVIDER=gemini` (or `openai`) it uses a model with the same rubric, and its own model calls
are traced, so judge cost shows up next to agent cost.

## Comparisons

Every ▲▼ compares the selected window with the **window of the same length right before it** (the last
hour against the hour before). The arrow colour follows whether the change is good: a rising error
rate is red.

## Ops copilot

Findings come from fixed rules over the same numbers: SLO breaches, success-rate drops ≥ 2 pts,
p95 regressions ≥ 30%, models or tools with ≥ 5% errors, cost per request up ≥ 25%, block-rate spikes,
judge pass rate < 85%. When a model is configured, it only writes the summary paragraph from those
findings. It cannot add findings of its own.
