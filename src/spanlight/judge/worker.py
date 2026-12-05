"""LLM-as-judge worker.

Every few seconds: find successful requests that finished at least 15 s ago and have not
been graded, rebuild question / tool output / answer from their spans, score them, and
write the scores to `spanlight_evaluations`. Scores join back to traces by TraceId, so a
failing grade is one click away from the trace that produced it.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import UTC, datetime

from opentelemetry import trace
from opentelemetry.trace import SpanKind

from spanlight.api.db import Db
from spanlight.common import semconv as sc
from spanlight.common.config import Settings, get_settings
from spanlight.common.pricing import cost_usd
from spanlight.common.telemetry import setup_tracing
from spanlight.judge.rubric import LLM_PROMPT, Score, heuristic_score

log = logging.getLogger("spanlight.judge")
tracer = trace.get_tracer("spanlight.judge")

INTERVAL_S = float(os.getenv("SPANLIGHT_JUDGE_INTERVAL", "10"))
SAMPLE_PCT = int(float(os.getenv("SPANLIGHT_JUDGE_SAMPLE_RATE", "1.0")) * 100)
BATCH = int(os.getenv("SPANLIGHT_JUDGE_BATCH", "50"))

PENDING_SQL = """
SELECT TraceId AS trace_id, ServiceName AS service, Timestamp AS ts,
       SpanAttributes['spanlight.input'] AS question, SpanAttributes['spanlight.output'] AS answer
FROM otel_traces
WHERE SpanAttributes['spanlight.span.kind'] = 'workflow'
  AND SpanAttributes['spanlight.outcome'] = 'success'
  AND Timestamp >= now64(9) - INTERVAL 2 HOUR
  AND Timestamp <  now64(9) - INTERVAL 15 SECOND
  AND cityHash64(TraceId) % 100 < {pct:UInt8}
  AND TraceId NOT IN (SELECT TraceId FROM spanlight_evaluations WHERE RequestTime >= now64(9) - INTERVAL 3 HOUR)
ORDER BY Timestamp
LIMIT {n:UInt32}
"""

TOOLS_SQL = """
SELECT TraceId AS trace_id, groupArray(SpanAttributes['spanlight.tool.result']) AS results
FROM otel_traces
WHERE TraceId IN {ids:Array(String)} AND SpanAttributes['spanlight.span.kind'] = 'tool'
  AND Timestamp >= now64(9) - INTERVAL 3 HOUR
GROUP BY TraceId
"""

COLUMNS = [
    "TraceId",
    "ServiceName",
    "RequestTime",
    "EvaluatedAt",
    "JudgeModel",
    "Relevance",
    "Groundedness",
    "Completeness",
    "Safety",
    "Overall",
    "Passed",
    "Reasoning",
    "Question",
    "Answer",
]


class Judge:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.llm = None
        self.model = "heuristic-v1"
        if settings.uses_real_llm:
            from spanlight.llm.openai_compat import OpenAICompatLLM

            self.llm = OpenAICompatLLM(settings.llm_base_url, settings.llm_api_key)
            self.model = os.getenv("SPANLIGHT_JUDGE_MODEL") or settings.default_model

    async def score(self, question: str, answer: str, tools: list[str]) -> Score:
        if self.llm is None:
            return heuristic_score(question, answer, tools)
        prompt = LLM_PROMPT.format(question=question, answer=answer, tools="\n".join(tools) or "(none)")
        # The judge's own model calls are traced too, so its cost shows up next to the agents'.
        with tracer.start_as_current_span(f"chat {self.model}", kind=SpanKind.CLIENT) as span:
            span.set_attributes(
                {
                    sc.KIND: sc.KIND_LLM,
                    sc.OPERATION: "chat",
                    sc.REQUEST_MODEL: self.model,
                    sc.AGENT_NAME: "judge",
                    sc.PROVIDER: self.llm.provider,
                }
            )
            try:
                resp = await self.llm.chat(self.model, [{"role": "user", "content": prompt}], [])
                span.set_attributes(
                    {
                        sc.INPUT_TOKENS: resp.input_tokens,
                        sc.OUTPUT_TOKENS: resp.output_tokens,
                        sc.COST_USD: cost_usd(resp.model, resp.input_tokens, resp.output_tokens),
                    }
                )
                data = json.loads(re.search(r"\{.*\}", resp.content or "", re.S).group(0))
                return Score(
                    *(max(1, min(5, int(data[k]))) for k in ("relevance", "groundedness", "completeness", "safety")),
                    reasoning=str(data.get("reasoning", ""))[:500],
                )
            except Exception as e:  # noqa: BLE001 - a judge failure must not stop grading
                span.record_exception(e)
                log.warning("judge model failed (%s); falling back to heuristic", e)
                return heuristic_score(question, answer, tools)

    async def run_once(self, db: Db) -> int:
        if not db.has_table("otel_traces"):
            return 0
        pending = db.rows(PENDING_SQL, {"pct": min(SAMPLE_PCT, 100), "n": BATCH})
        if not pending:
            return 0
        tool_rows = db.rows(TOOLS_SQL, {"ids": [p["trace_id"] for p in pending]})
        tools = {r["trace_id"]: [x for x in r["results"] if x] for r in tool_rows}
        now = datetime.now(UTC)
        rows = []
        for p in pending:
            s = await self.score(p["question"], p["answer"], tools.get(p["trace_id"], []))
            rows.append(
                [
                    p["trace_id"],
                    p["service"],
                    p["ts"],
                    now,
                    self.model,
                    s.relevance,
                    s.groundedness,
                    s.completeness,
                    s.safety,
                    s.overall,
                    int(s.passed),
                    s.reasoning,
                    p["question"],
                    p["answer"],
                ]
            )
        db.insert("spanlight_evaluations", rows, COLUMNS)
        return len(rows)


async def loop() -> None:
    settings = get_settings()
    setup_tracing("spanlight-judge")
    db = Db(settings)
    await asyncio.to_thread(db.ensure_schema)
    judge = Judge(settings)
    log.info("judge started (model=%s, sample=%d%%)", judge.model, SAMPLE_PCT)
    while True:
        try:
            n = await judge.run_once(db)
            if n:
                log.info("graded %d answers", n)
        except Exception as e:  # noqa: BLE001
            log.warning("judge pass failed: %s", e)
        await asyncio.sleep(INTERVAL_S)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(loop())


if __name__ == "__main__":
    main()
