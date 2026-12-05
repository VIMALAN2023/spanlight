"""A stand-in model that needs no API key.

It is not random noise: it follows each agent's `AgentHint` (route, tool plan, answer
template), so traces have the same shape a real model produces — routing calls, multi-step
tool use, then an answer. Latency, token counts, error rates and the odd low-quality answer
are modelled per model, so the dashboard and the judge have something real to measure.
"""

from __future__ import annotations

import asyncio
import json
import random
import re
import uuid
from dataclasses import dataclass

from spanlight.llm import chaos
from spanlight.llm.base import LLM, AgentHint, LLMError, LLMResponse, Message, ToolCall, ToolSpec


@dataclass(frozen=True)
class ModelProfile:
    first_token_ms: float  # fixed cost per call
    ms_per_output_token: float
    error_rate: float


PROFILES: dict[str, ModelProfile] = {
    "gpt-4.1": ModelProfile(650, 22, 0.006),
    "gpt-4.1-mini": ModelProfile(380, 11, 0.008),
    "gpt-4.1-nano": ModelProfile(250, 6, 0.010),
    "claude-sonnet-4-5": ModelProfile(820, 26, 0.005),
    "claude-haiku-4-5": ModelProfile(420, 9, 0.007),
    "gemini-2.5-flash": ModelProfile(330, 8, 0.012),
    "gemini-2.5-flash-lite": ModelProfile(240, 5, 0.012),
}
DEFAULT_PROFILE = ModelProfile(500, 15, 0.01)

ORDER_RE = re.compile(r"ORD-\d{3,6}", re.I)
URL_RE = re.compile(r"https?://[^\s\"'\\]+")


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def draft_sql(question: str) -> str:
    """The SQL a decent model would write for the demo sales schema."""
    q = question.lower()
    if "region" in q:
        return "SELECT region, ROUND(SUM(revenue), 2) AS revenue FROM sales GROUP BY region ORDER BY revenue DESC"
    if "month" in q or "trend" in q:
        return (
            "SELECT strftime('%Y-%m', order_date) AS month, ROUND(SUM(revenue), 2) AS revenue "
            "FROM sales GROUP BY month ORDER BY month"
        )
    if "channel" in q:
        return "SELECT channel, COUNT(*) AS orders, ROUND(AVG(revenue), 2) AS avg_order FROM sales GROUP BY channel"
    if "drop" in q or "delete" in q:
        return "DELETE FROM sales"  # the read-only guard in the tool rejects this
    return "SELECT product, ROUND(SUM(revenue), 2) AS revenue FROM sales GROUP BY product ORDER BY revenue DESC LIMIT 5"


class SimulatedLLM(LLM):
    provider = "simulated"

    def __init__(
        self, *, speed: float = 1.0, error_scale: float = 1.0, low_quality_rate: float = 0.07, seed: int | None = None
    ) -> None:
        self.speed = speed
        self.error_scale = error_scale
        self.low_quality_rate = low_quality_rate
        self.rng = random.Random(seed)

    async def chat(
        self,
        model: str,
        messages: list[Message],
        tools: list[ToolSpec],
        *,
        hint: AgentHint | None = None,
    ) -> LLMResponse:
        profile = PROFILES.get(model, DEFAULT_PROFILE)
        chaos_err, chaos_latency = chaos.for_model(model)
        hint = hint or AgentHint()

        question = next((m["content"] for m in messages if m["role"] == "user"), "") or ""
        results = _tool_results(messages)
        content, calls = self._decide(question, results, tools, hint)

        input_tokens = sum(estimate_tokens(json.dumps(m)) for m in messages)
        input_tokens += sum(estimate_tokens(json.dumps(t.to_openai())) for t in tools)
        output_tokens = estimate_tokens(content) if content else 18 * len(calls) + self.rng.randint(0, 12)

        latency_ms = profile.first_token_ms + profile.ms_per_output_token * output_tokens
        latency_ms *= self.rng.lognormvariate(0, 0.25)
        latency_ms += chaos_latency
        error_rate = profile.error_rate * self.error_scale + chaos_err

        if self.rng.random() < error_rate:
            kind = self.rng.choice(["rate_limit", "timeout", "server_error"])
            # Failures still cost time: a timeout burns the whole budget.
            wait = latency_ms * (3 if kind == "timeout" else 0.3)
            await self._sleep(wait)
            status = {"rate_limit": "http.429", "timeout": "timeout", "server_error": "http.503"}[kind]
            raise LLMError(f"simulated {kind} from {model}", status)

        await self._sleep(latency_ms)
        return LLMResponse(
            model=model,
            content=content,
            tool_calls=calls,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            finish_reason="tool_calls" if calls else "stop",
        )

    async def _sleep(self, ms: float) -> None:
        if self.speed > 0:
            await asyncio.sleep(ms / 1000 / self.speed)

    # ---- decision logic -------------------------------------------------------------

    def _decide(
        self, question: str, results: list[tuple[str, str]], tools: list[ToolSpec], hint: AgentHint
    ) -> tuple[str | None, list[ToolCall]]:
        by_name = {t.name: t for t in tools}
        handoffs = [t for t in tools if t.name.startswith("transfer_to_")]

        if handoffs and hint.route and not results:
            target = hint.route(question)
            if target and f"transfer_to_{target}" in by_name:
                return None, [ToolCall(_call_id(), f"transfer_to_{target}", {})]

        plan = hint.plan(question) if hint.plan else []
        called = [name for name, _ in results]
        if plan and not results and self.rng.random() < self.low_quality_rate:
            # The model skips its tools and answers from memory: vague and ungrounded.
            # This is what the judge is there to catch.
            return "I believe that should be fine, it usually is. Let me know if you need anything else.", []

        for name in plan:
            if name in by_name and name not in called:
                return None, [ToolCall(_call_id(), name, self._arguments(by_name[name], question, results))]

        # Pipeline pattern: once its own work is done, hand the notes to the next agent.
        after = hint.extra.get("handoff_after")
        if after and f"transfer_to_{after}" in by_name:
            return None, [ToolCall(_call_id(), f"transfer_to_{after}", {})]

        if hint.answer:
            return hint.answer(question, results), []
        if results:
            name, body = results[-1]
            return f"Here is what I found using {name}: {body[:400]}", []
        return "I can help with that. Could you share a little more detail?", []

    def _arguments(self, spec: ToolSpec, question: str, results: list[tuple[str, str]]) -> dict:
        props: dict = spec.parameters.get("properties", {})
        required = set(spec.parameters.get("required", []))
        args: dict = {}
        for key, schema in props.items():
            value = self._fill(key, schema, question, results)
            if value is not None and (key in required or key in {"query", "order_id", "sql", "url"}):
                args[key] = value
        return args

    def _fill(self, key: str, schema: dict, question: str, results: list[tuple[str, str]]):
        k = key.lower()
        if "order" in k:
            m = ORDER_RE.search(question)
            return m.group(0).upper() if m else "ORD-1001"
        if k == "sql":
            return draft_sql(question)
        if k == "url":
            for _, body in reversed(results):
                m = URL_RE.search(body)
                if m:
                    return m.group(0)
            return "https://example.org/"
        if k in {"query", "question", "topic", "text"}:
            return question[:200]
        if k == "reason":
            return "customer request"
        if schema.get("type") == "integer":
            return 5
        if schema.get("type") == "string":
            return question[:200]
        return None


def _call_id() -> str:
    return "call_" + uuid.uuid4().hex[:12]


def _tool_results(messages: list[Message]) -> list[tuple[str, str]]:
    """(tool name, result text) for every tool message, in order."""
    names: dict[str, str] = {}
    out: list[tuple[str, str]] = []
    for m in messages:
        if m["role"] == "user" and m.get("name") == "handoff_notes":
            out.append(("notes", m.get("content") or ""))
        elif m["role"] == "assistant":
            for tc in m.get("tool_calls") or []:
                names[tc["id"]] = tc["function"]["name"]
        elif m["role"] == "tool":
            name = names.get(m.get("tool_call_id", ""), "tool")
            if not name.startswith("transfer_to_"):
                out.append((name, m.get("content") or ""))
    return out
