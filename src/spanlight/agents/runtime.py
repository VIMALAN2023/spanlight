"""A small, framework-free agent runtime with first-class tracing.

One user request produces one trace:

    workflow support-desk                    (spanlight.span.kind=workflow, outcome on it)
    ├── guardrail prompt_injection           (input)
    ├── guardrail pii_redaction              (input)
    ├── invoke_agent triage
    │   └── chat gpt-4.1-nano                (tokens, cost, finish reason)
    ├── invoke_agent orders
    │   ├── chat gpt-4.1-mini
    │   ├── execute_tool get_order
    │   │   └── tools/call get_order         (emitted by the MCP server, same trace)
    │   └── chat gpt-4.1-mini
    ├── guardrail pii_redaction              (output)
    └── guardrail answer_validation          (output)

The runtime is deliberately hand-rolled rather than built on an agent framework, so the
instrumentation is explicit and easy to read. The same span shapes can be produced from
AutoGen, LangGraph or the OpenAI Agents SDK with a callback handler.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Protocol

from opentelemetry import trace
from opentelemetry.trace import SpanKind, Status, StatusCode

from spanlight.agents.apps import Agent, AgentApp
from spanlight.agents.guardrails import Guardrail
from spanlight.common import semconv as sc
from spanlight.common.config import Settings
from spanlight.common.pricing import cost_usd
from spanlight.common.telemetry import preview
from spanlight.llm.base import LLM, LLMError, LLMResponse, Message, ToolSpec

tracer = trace.get_tracer("spanlight.agents")

MAX_STEPS_PER_AGENT = 6
MAX_HANDOFFS = 4
RETRYABLE = {"http.429", "http.503"}

BLOCKED_REPLY = "Sorry, I can't help with that request."
FAILED_REPLY = "Sorry, something went wrong on our side. Please try again in a moment."


class ToolExecutor(Protocol):
    async def specs(self) -> dict[str, ToolSpec]: ...

    async def call(self, name: str, arguments: dict) -> tuple[str, bool]:
        """Returns (text, is_error)."""
        ...


@dataclass
class RunResult:
    answer: str
    outcome: str
    trace_id: str
    agents: list[str]
    latency_ms: float
    blocked_by: str | None = None
    error: str | None = None


@dataclass
class _Totals:
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0
    llm_calls: int = 0
    tool_calls: int = 0
    agents: list[str] = field(default_factory=list)


class _Blocked(Exception):
    def __init__(self, guard: str, reason: str) -> None:
        super().__init__(reason)
        self.guard = guard


class Runtime:
    def __init__(self, app: AgentApp, llm: LLM, tools: ToolExecutor, settings: Settings) -> None:
        self.app = app
        self.llm = llm
        self.tools = tools
        self.settings = settings

    def _model(self, agent: Agent) -> str:
        return self.settings.llm_model_override or agent.model

    # ---- entry point ------------------------------------------------------------------

    async def run(self, message: str, *, session_id: str, user_id: str) -> RunResult:
        started = time.perf_counter()
        totals = _Totals()
        with tracer.start_as_current_span(f"workflow {self.app.name}", kind=SpanKind.SERVER) as root:
            root.set_attributes(
                {
                    sc.KIND: sc.KIND_WORKFLOW,
                    sc.CONVERSATION_ID: session_id,
                    sc.USER_ID: user_id,
                    sc.INPUT_PREVIEW: preview(message),
                }
            )
            trace_id = format(root.get_span_context().trace_id, "032x")
            outcome, answer, blocked_by, error = sc.OUTCOME_SUCCESS, "", None, None
            try:
                text = self._guard(self.app.input_guards, "input", message)
                answer = await self._run_agents(text, totals)
                answer = self._guard(self.app.output_guards, "output", answer)
            except _Blocked as b:
                outcome, answer, blocked_by = sc.OUTCOME_BLOCKED, BLOCKED_REPLY, b.guard
            except LLMError as e:
                outcome, answer, error = sc.OUTCOME_FAILED, FAILED_REPLY, e.error_type
                root.set_attribute(sc.ERROR_TYPE, e.error_type)
                root.set_status(Status(StatusCode.ERROR, str(e)))
            except Exception as e:  # a bug, not a model failure: still close the trace cleanly
                outcome, answer, error = sc.OUTCOME_FAILED, FAILED_REPLY, type(e).__name__
                root.record_exception(e)
                root.set_attribute(sc.ERROR_TYPE, type(e).__name__)
                root.set_status(Status(StatusCode.ERROR, str(e)))

            root.set_attributes(
                {
                    sc.OUTCOME: outcome,
                    sc.OUTPUT_PREVIEW: preview(answer),
                    sc.AGENT_PATH: " > ".join(totals.agents),
                    sc.TOTAL_INPUT_TOKENS: totals.input_tokens,
                    sc.TOTAL_OUTPUT_TOKENS: totals.output_tokens,
                    sc.TOTAL_COST_USD: round(totals.cost, 8),
                    sc.LLM_CALLS: totals.llm_calls,
                    sc.TOOL_CALLS: totals.tool_calls,
                }
            )
            if blocked_by:
                root.set_attribute(sc.GUARDRAIL_NAME, blocked_by)

        return RunResult(
            answer,
            outcome,
            trace_id,
            totals.agents,
            round((time.perf_counter() - started) * 1000, 1),
            blocked_by,
            error,
        )

    # ---- guardrails -------------------------------------------------------------------

    def _guard(self, guards: list[Guardrail], stage: str, text: str) -> str:
        for g in guards:
            with tracer.start_as_current_span(f"guardrail {g.name}") as span:
                verdict = g.check(text)
                span.set_attributes(
                    {
                        sc.KIND: sc.KIND_GUARDRAIL,
                        sc.GUARDRAIL_NAME: g.name,
                        sc.GUARDRAIL_STAGE: stage,
                        sc.GUARDRAIL_DECISION: verdict.decision,
                    }
                )
                if verdict.reason:
                    span.add_event("guardrail.triggered", {"reason": verdict.reason})
                if verdict.decision == "block":
                    raise _Blocked(g.name, verdict.reason)
                text = verdict.text
        return text

    # ---- agents -----------------------------------------------------------------------

    async def _run_agents(self, question: str, totals: _Totals) -> str:
        agent = self.app.agents[self.app.entry]
        notes: str | None = None
        for _ in range(MAX_HANDOFFS + 1):
            kind, value, new_notes = await self._run_agent(agent, question, notes, totals)
            if kind == "answer":
                return value
            agent, notes = self.app.agents[value], new_notes
        return "I couldn't complete that request."

    async def _run_agent(
        self, agent: Agent, question: str, notes: str | None, totals: _Totals
    ) -> tuple[str, str, str | None]:
        totals.agents.append(agent.name)
        model = self._model(agent)
        with tracer.start_as_current_span(f"invoke_agent {agent.name}") as span:
            span.set_attributes(
                {
                    sc.KIND: sc.KIND_AGENT,
                    sc.OPERATION: "invoke_agent",
                    sc.AGENT_NAME: agent.name,
                    sc.REQUEST_MODEL: model,
                    sc.PROVIDER: self.llm.provider,
                }
            )
            all_specs = await self.tools.specs()
            tools = [all_specs[t] for t in agent.tools if t in all_specs]
            tools += [self._handoff_spec(self.app.agents[h]) for h in agent.handoffs]

            messages: list[Message] = [
                {"role": "system", "content": agent.instructions},
                {"role": "user", "content": question},
            ]
            if notes:
                messages.append({"role": "user", "name": "handoff_notes", "content": notes})
            tool_outputs: list[str] = []

            for _ in range(MAX_STEPS_PER_AGENT):
                resp = await self._chat(agent, model, messages, tools, totals)
                if not resp.tool_calls:
                    return "answer", resp.content or "", None

                messages.append(
                    {
                        "role": "assistant",
                        "content": resp.content,
                        "tool_calls": [
                            {
                                "id": c.id,
                                "type": "function",
                                "function": {"name": c.name, "arguments": json.dumps(c.arguments)},
                                **c.extra,
                            }
                            for c in resp.tool_calls
                        ],
                    }
                )
                for call in resp.tool_calls:
                    if call.name.startswith("transfer_to_"):
                        target = call.name.removeprefix("transfer_to_")
                        if target not in self.app.agents:
                            messages.append(
                                {"role": "tool", "tool_call_id": call.id, "content": f"unknown agent {target}"}
                            )
                            continue
                        span.set_attribute(sc.HANDOFF_TO, target)
                        span.add_event("handoff", {"to": target})
                        return "handoff", target, "\n".join(tool_outputs) or None
                    text = await self._tool(call.name, call.id, call.arguments, totals)
                    tool_outputs.append(text)
                    messages.append({"role": "tool", "tool_call_id": call.id, "content": text})
            return "answer", "I ran out of steps before finishing.", None

    @staticmethod
    def _handoff_spec(target: Agent) -> ToolSpec:
        return ToolSpec(
            name=f"transfer_to_{target.name}",
            description=f"Hand the conversation to the {target.name} agent. {target.description}",
            parameters={"type": "object", "properties": {}},
        )

    # ---- model calls ------------------------------------------------------------------

    async def _chat(
        self, agent: Agent, model: str, messages: list[Message], tools: list[ToolSpec], totals: _Totals
    ) -> LLMResponse:
        """One logical model call; a retryable failure is retried once, each attempt its own span."""
        for attempt in (1, 2):
            with tracer.start_as_current_span(f"chat {model}", kind=SpanKind.CLIENT) as span:
                span.set_attributes(
                    {
                        sc.KIND: sc.KIND_LLM,
                        sc.OPERATION: "chat",
                        sc.PROVIDER: self.llm.provider,
                        sc.REQUEST_MODEL: model,
                        sc.AGENT_NAME: agent.name,
                        sc.RETRY_ATTEMPT: attempt,
                        sc.INPUT_PREVIEW: preview(messages[-1].get("content") or ""),
                    }
                )
                try:
                    resp = await self.llm.chat(model, messages, tools, hint=agent.hint)
                except LLMError as e:
                    totals.llm_calls += 1
                    span.set_attribute(sc.ERROR_TYPE, e.error_type)
                    span.record_exception(e)
                    span.set_status(Status(StatusCode.ERROR, str(e)))
                    if attempt == 2 or e.error_type not in RETRYABLE:
                        raise
                else:
                    cost = cost_usd(resp.model, resp.input_tokens, resp.output_tokens)
                    totals.llm_calls += 1
                    totals.input_tokens += resp.input_tokens
                    totals.output_tokens += resp.output_tokens
                    totals.cost += cost
                    out = resp.content or ", ".join(f"{c.name}({json.dumps(c.arguments)})" for c in resp.tool_calls)
                    span.set_attributes(
                        {
                            sc.RESPONSE_MODEL: resp.model,
                            sc.INPUT_TOKENS: resp.input_tokens,
                            sc.OUTPUT_TOKENS: resp.output_tokens,
                            sc.FINISH_REASONS: [resp.finish_reason],
                            sc.COST_USD: cost,
                            sc.OUTPUT_PREVIEW: preview(out),
                        }
                    )
                    return resp
            # Back off before the retry (skipped when the simulator runs at speed 0 in tests).
            await asyncio.sleep(0.4 if getattr(self.llm, "speed", 1) > 0 else 0)
        raise AssertionError("unreachable")

    # ---- tool calls -------------------------------------------------------------------

    async def _tool(self, name: str, call_id: str, arguments: dict, totals: _Totals) -> str:
        totals.tool_calls += 1
        with tracer.start_as_current_span(f"execute_tool {name}") as span:
            span.set_attributes(
                {
                    sc.KIND: sc.KIND_TOOL,
                    sc.OPERATION: "execute_tool",
                    sc.TOOL_NAME: name,
                    sc.TOOL_CALL_ID: call_id,
                    sc.TOOL_ARGS: preview(json.dumps(arguments)),
                }
            )
            try:
                text, is_error = await self.tools.call(name, arguments)
            except Exception as e:  # transport failure: the model is told, the trace shows it
                text, is_error = f"tool unavailable: {e}", True
                span.record_exception(e)
            span.set_attribute(sc.TOOL_RESULT, preview(text))
            if is_error:
                span.set_attribute(sc.ERROR_TYPE, "tool_error")
                span.set_status(Status(StatusCode.ERROR, text[:200]))
            return text
