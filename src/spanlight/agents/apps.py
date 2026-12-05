"""The three demo agent apps. Each shows a different orchestration pattern.

| app                | pattern                 | agents                       |
|--------------------|-------------------------|------------------------------|
| support-desk       | router -> specialists   | triage, orders, tech         |
| research-assistant | pipeline (handoff)      | researcher -> writer         |
| data-analyst       | single agent, tool loop | analyst                      |

`AgentHint`s script the simulated model. With a real provider they are ignored and the
model decides from the instructions and tool descriptions alone.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from spanlight.agents.guardrails import (
    AnswerQuality,
    DestructiveRequest,
    Guardrail,
    PIIRedaction,
    PromptInjection,
)
from spanlight.llm.base import AgentHint


@dataclass
class Agent:
    name: str
    description: str
    instructions: str
    model: str
    tools: list[str] = field(default_factory=list)
    handoffs: list[str] = field(default_factory=list)
    hint: AgentHint = field(default_factory=AgentHint)


@dataclass
class AgentApp:
    name: str
    title: str
    entry: str
    agents: dict[str, Agent]
    input_guards: list[Guardrail]
    output_guards: list[Guardrail]


def _has(text: str, *words: str) -> bool:
    t = text.lower()
    return any(w in t for w in words)


def _loads(body: str) -> dict:
    try:
        return json.loads(body)
    except (json.JSONDecodeError, TypeError):
        return {}


# ---- support desk -------------------------------------------------------------------

ORDER_WORDS = (
    "order",
    "ord-",
    "refund",
    "return",
    "invoice",
    "charge",
    "billing",
    "payment",
    "shipping",
    "delivery",
    "parcel",
    "cancel",
    "warranty",
)
TECH_WORDS = (
    "password",
    "crash",
    "2fa",
    "two-factor",
    "login",
    "log in",
    "sign in",
    "app",
    "export",
    "error",
    "bug",
    "account",
)


def _triage_route(q: str) -> str | None:
    if _has(q, *ORDER_WORDS):
        return "orders"
    if _has(q, *TECH_WORDS):
        return "tech"
    return None


def _orders_plan(q: str) -> list[str]:
    if re.search(r"ORD-\d+", q, re.I):
        plan = ["get_order"]
        if _has(q, "refund", "return", "money back"):
            plan.append("create_refund")
        return plan
    return ["search_kb"]


def _support_answer(q: str, results: list[tuple[str, str]]) -> str:
    parts = []
    for name, body in results:
        data = _loads(body)
        if name == "get_order" and data:
            when = f", delivered on {data['delivered_on']}" if data.get("delivered_on") else ""
            parts.append(
                f"Order {data['order_id']} ({data['product']}, ${data['amount']:.2f}) is {data['status']}{when}."
            )
        elif name == "create_refund" and data:
            if data.get("approved"):
                parts.append(
                    f"I've started a refund of ${data['refund_amount']:.2f}; it should arrive within "
                    f"{data['eta_business_days']} business days."
                )
            else:
                parts.append(f"I couldn't start a refund: {data.get('reason')}.")
        elif name == "search_kb" and data.get("articles"):
            a = data["articles"][0]
            parts.append(f"From our help centre ({a['title']}): {a['body']}")
        elif not data:
            parts.append(f"I wasn't able to complete that step ({body[:120]}). Please try again shortly.")
    return " ".join(parts) or "Could you share your order number so I can look into it?"


SUPPORT_DESK = AgentApp(
    name="support-desk",
    title="Customer support desk",
    entry="triage",
    agents={
        "triage": Agent(
            name="triage",
            description="Greets customers and routes them to the right specialist.",
            instructions="You are the front desk of an electronics shop. Route order, billing, refund and "
            "shipping questions to `orders`, and account or app problems to `tech`. Answer small "
            "talk yourself in one sentence.",
            model="gpt-4.1-nano",
            handoffs=["orders", "tech"],
            hint=AgentHint(
                route=_triage_route,
                answer=lambda q, r: (
                    "Hi! I can help with orders, refunds, billing and account or app problems. What do you need?"
                ),
            ),
        ),
        "orders": Agent(
            name="orders",
            description="Handles orders, refunds, returns, billing and shipping.",
            instructions="Help with orders, refunds and billing. Always look the order up before answering "
            "and only promise refunds the create_refund tool approved. Cite help articles for "
            "policy questions.",
            model="gpt-4.1-mini",
            tools=["get_order", "create_refund", "search_kb"],
            hint=AgentHint(plan=_orders_plan, answer=_support_answer),
        ),
        "tech": Agent(
            name="tech",
            description="Handles login, password, 2FA, crashes and data export.",
            instructions="Solve account and app problems using the knowledge base. Give numbered steps.",
            model="claude-haiku-4-5",
            tools=["search_kb"],
            hint=AgentHint(plan=lambda q: ["search_kb"], answer=_support_answer),
        ),
    },
    input_guards=[PromptInjection(), PIIRedaction()],
    output_guards=[PIIRedaction(), AnswerQuality()],
)


# ---- research assistant -------------------------------------------------------------


def _writer_answer(q: str, results: list[tuple[str, str]]) -> str:
    notes = next((body for name, body in results if name == "notes"), "")
    page = _loads(notes.split("\n")[-1]) if notes else {}
    if page.get("text"):
        return (
            f"Summary: {page['text']} In short, the evidence points to concrete practices rather than "
            f"one-off fixes. Source: {page['title']} ({page['url']})."
        )
    hits = re.findall(r'"title": "([^"]+)"', notes)
    if hits:
        return (
            f"I found related material ({', '.join(hits[:2])}) but couldn't open the full text, so treat "
            f"this as a pointer rather than an answer."
        )
    return "I couldn't find good sources for that question."


RESEARCH_ASSISTANT = AgentApp(
    name="research-assistant",
    title="Research assistant",
    entry="researcher",
    agents={
        "researcher": Agent(
            name="researcher",
            description="Finds and reads sources.",
            instructions="Search the library, open the most relevant page, then hand your notes to the "
            "writer. Do not write the final answer yourself.",
            model="claude-sonnet-4-5",
            tools=["web_search", "fetch_page"],
            handoffs=["writer"],
            hint=AgentHint(plan=lambda q: ["web_search", "fetch_page"], extra={"handoff_after": "writer"}),
        ),
        "writer": Agent(
            name="writer",
            description="Writes a short cited summary from research notes.",
            instructions="Write a three-sentence answer from the notes. Cite the source title and URL. "
            "Say so when the notes don't answer the question.",
            model="gpt-4.1-mini",
            hint=AgentHint(answer=_writer_answer),
        ),
    },
    input_guards=[PromptInjection()],
    output_guards=[AnswerQuality()],
)


# ---- data analyst -------------------------------------------------------------------


def _analyst_answer(q: str, results: list[tuple[str, str]]) -> str:
    sql_result = next((_loads(b) for n, b in reversed(results) if n == "run_sql"), {})
    if not sql_result.get("rows"):
        err = next((b for n, b in reversed(results) if n == "run_sql"), "")
        return f"The query didn't return data ({err[:120]})." if err else "I couldn't query the data."
    cols, rows = sql_result["columns"], sql_result["rows"]
    lines = [", ".join(f"{c}={v}" for c, v in zip(cols, row, strict=False)) for row in rows[:6]]
    top = rows[0]
    return (
        f"Top result: {top[0]} with {top[-1]}. Full breakdown — "
        + "; ".join(lines)
        + ". (Source: sales table, read-only query.)"
    )


DATA_ANALYST = AgentApp(
    name="data-analyst",
    title="Sales data analyst",
    entry="analyst",
    agents={
        "analyst": Agent(
            name="analyst",
            description="Answers questions about sales data with SQL.",
            instructions="Answer questions about the sales data. Check the schema, write one read-only SQLite "
            "query, then explain the result in plain language with the key numbers.",
            model="gpt-4.1",
            tools=["describe_tables", "run_sql"],
            hint=AgentHint(plan=lambda q: ["describe_tables", "run_sql"], answer=_analyst_answer),
        ),
    },
    input_guards=[PromptInjection(), DestructiveRequest()],
    output_guards=[AnswerQuality()],
)


APPS: dict[str, AgentApp] = {a.name: a for a in (SUPPORT_DESK, RESEARCH_ASSISTANT, DATA_ANALYST)}
