# Spanlight

**Observability for multi-agent AI systems.** Spanlight traces every agent handoff, model call, MCP tool call and guardrail with OpenTelemetry, stores the traces in ClickHouse, grades answers with an LLM judge, and shows it all on one dashboard: reliability against SLOs, latency, cost per model, answer quality, guardrail activity and agent topology. An ops copilot tells you what changed and where to look first.

![CI](https://github.com/VIMALAN2023/spanlight/actions/workflows/ci.yml/badge.svg)

> Runs entirely on your machine with one command and **no API key**: three demo agent apps on a realistic simulated model, plus a load generator that injects incidents. Add a free Gemini key (or any OpenAI-compatible key) to run the agents and the judge on a real model.

![Overview](docs/screenshots/overview.png)

## What it shows

| | Feature | How it works |
|---|---|---|
| 🧭 | **Ops copilot** | Rules compare the current window with the previous one: SLO breaches, model or tool error spikes, latency and cost regressions, guardrail spikes, quality drops. Each finding links to the traces behind it. A model (optional) only writes the summary and cannot invent findings. |
| 🎯 | **SLOs and error budgets** | 99% success target, per-service p95 targets, burn rate per service. Health is computed from the numbers, not set by hand. |
| 🌊 | **Trace waterfall** | Every request as a span tree: guardrails, agents, model calls (tokens, cost, finish reason), tool calls, and the **MCP server's own spans in the same trace**. |
| 🕸 | **Live topology** | App → agent → model/tool graph built from parent/child spans, with handoff edges. Edge width = volume, red = errors. |
| 💸 | **Cost per model** | Each call is priced when it happens and the cost is stored on the span. Spend, share, cost per call, output tokens/s. |
| ⚖️ | **LLM-as-judge** | Grades finished answers on relevance, groundedness (facts checked against the trace's tool output), completeness and safety. Failing answers link to their traces. |
| 🛡 | **Guardrails** | Prompt-injection, PII redaction, destructive-request and answer-validation checks before and after the model. Runs, blocks and redactions per check. |
| 🖥 | **Infrastructure** | CPU, memory and load from the Collector's hostmetrics receiver. |

<table>
<tr>
<td><img src="docs/screenshots/trace.png" alt="Trace waterfall"></td>
<td><img src="docs/screenshots/agents.png" alt="Agent topology"></td>
</tr>
</table>

## Architecture

```mermaid
flowchart LR
    LG[Load generator<br/>+ incident injection] --> SD & RA & DA
    subgraph Agents["Demo agent apps (FastAPI)"]
      SD[support-desk<br/>router → specialists]
      RA[research-assistant<br/>pipeline handoff]
      DA[data-analyst<br/>single agent + SQL]
    end
    SD & RA & DA -- MCP streamable HTTP<br/>traceparent in _meta --> T[MCP tool server]
    SD & RA & DA & T -- OTLP --> C[OTel Collector<br/>+ hostmetrics]
    C --> CH[(ClickHouse<br/>otel_traces · otel_metrics)]
    J[LLM judge worker] <--> CH
    API[Query API<br/>FastAPI] --> CH
    UI[React dashboard] --> API
```

- **Standard telemetry.** Spans use the [OpenTelemetry GenAI semantic conventions](https://opentelemetry.io/docs/specs/semconv/gen-ai/) (`gen_ai.operation.name`, `gen_ai.usage.input_tokens`, `gen_ai.agent.name`…), so the same traces work in Jaeger, Grafana Tempo or any OTLP backend. Spanlight adds a few `spanlight.*` attributes for what the conventions don't cover yet: outcome, guardrail verdicts, cost.
- **Trace context across MCP.** The agent's tool call and the tool server's handling of it are one trace. The MCP SDK carries W3C `traceparent` in the request `_meta`.
- **ClickHouse as the store.** The Collector's ClickHouse exporter writes spans; every dashboard number is one SQL query over them (see [`queries.py`](src/spanlight/api/queries.py)).
- **Three orchestration patterns**, so the dashboard has different trace shapes: router → specialists (support desk), a sequential pipeline with handoff notes (research), and a single agent in a tool loop (SQL analyst).

## Quick start

```bash
docker compose up --build
```

Open **http://localhost:8080**. No API key needed: the agents run on a realistic simulated model. The load generator sends a burst of 150 requests, then about 1 request/s, and starts an incident every 10 minutes (a model starts failing or slows down). Watch the copilot pick it up.

**Real model (optional):** `cp .env.example .env`, then set `SPANLIGHT_LLM_PROVIDER=gemini` and `SPANLIGHT_LLM_API_KEY` (a free [Gemini key](https://aistudio.google.com/apikey) works). The agents, the judge and the copilot summary then use Gemini. For OpenAI, Ollama or vLLM, use `SPANLIGHT_LLM_PROVIDER=openai` with `SPANLIGHT_LLM_BASE_URL`.

| URL | What |
|---|---|
| http://localhost:8080 | Dashboard and API (`/api/...`, OpenAPI at `/docs`) |
| http://localhost:8001/docs | support-desk agent (also 8002 research-assistant, 8003 data-analyst) |
| http://localhost:8123 | ClickHouse HTTP (user/pass `spanlight`) |

Try it by hand:

```bash
curl -s localhost:8001/chat -H 'content-type: application/json' -d '{"message": "I want a refund for ORD-1003"}'

# Break a model for 3 minutes and watch the overview page (simulated model only)
curl -s localhost:8001/chaos -H 'content-type: application/json' -d '{"model": "gpt-4.1-mini", "error_rate": 0.5, "duration_s": 180}'
```

<details>
<summary><b>Develop with hot reload</b></summary>

<br>

ClickHouse and the Collector in Docker, everything else from source:

```bash
uv sync
docker compose up clickhouse otel-collector -d
uv run spanlight-tools &              # MCP tools on :8100
SPANLIGHT_APP=support-desk PORT=8001 uv run --env-file .env spanlight-agents &
uv run spanlight-api &                # :8080
cd dashboard && npm install && npm run dev   # :5173, proxies /api
```

</details>

## Metric definitions

Every number is defined in [docs/metrics.md](docs/metrics.md). The main decisions:

- **Requests, not spans.** One user message is one request, however many steps it took.
- **Blocked is not failed.** A guardrail stopping a prompt-injection attempt is the system working. Blocked requests are excluded from success and error rates and get their own block rate.
- **Latency is measured on successful requests.** Blocked requests return in microseconds and would make p50 look better than users experience it.
- **Cost is fixed at call time.** Each span stores its own cost, so a later price change never rewrites history.
- **Pass = no criterion below 3.** One made-up number or one leak fails an answer, even if everything else is perfect.

## Project layout

```
src/spanlight/
  agents/     runtime.py (traced agent loop), apps.py (3 demo apps), guardrails.py, mcp_tools.py, app.py (FastAPI)
  tools/      MCP tool server (support, research, SQL) over synthetic data
  llm/        provider interface, OpenAI-compatible client, simulated model, fault injection
  api/        ClickHouse queries, ops copilot, FastAPI app (also serves the dashboard)
  judge/      rubric + grading worker
  loadgen/    traffic and incident generator
  common/     OTel setup, semantic-convention names, pricing
dashboard/    React + TypeScript + Recharts
deploy/       OTel Collector config
tests/        end-to-end agent runs (real runtime + in-process MCP server), metric and judge unit tests
```

## Tests

```bash
uv sync
uv run pytest -q    # 23 tests, no Docker or API key needed
```

The end-to-end tests run the real runtime against the **real MCP server in-process** with the simulated model, and assert on the emitted spans: routing, GenAI attributes, cost, guardrail blocks before any model call, retries on outages, tool errors, and that the MCP server's span joins the agent's trace.

## Roadmap

- ClickHouse materialized views for per-minute roll-ups (faster 7-day queries)
- Alert rules with webhook / Slack delivery
- Prompt and model version comparison (A/B by `gen_ai.request.model` and a prompt-version attribute)
- Span-to-log correlation via the OTel logs pipeline

## License

MIT. All data is synthetic: demo orders, documents and sales figures are generated.
