"""Synthetic, deterministic demo data. No real customers, orders or documents."""

from __future__ import annotations

import random
import sqlite3
from datetime import date, timedelta

TODAY = date(2026, 11, 30)

KB_ARTICLES = [
    {
        "id": "KB-101",
        "title": "Returns and refunds",
        "body": "Items can be returned within 30 days of delivery for a full refund to the original payment "
        "method. Refunds are processed within 5 business days. Opened software is not refundable.",
    },
    {
        "id": "KB-102",
        "title": "Shipping times",
        "body": "Standard shipping takes 3-5 business days, express 1-2 days. Orders placed before 2pm ship "
        "the same day. Tracking links are emailed when the parcel leaves the warehouse.",
    },
    {
        "id": "KB-103",
        "title": "Reset your password",
        "body": "Use 'Forgot password' on the sign-in page. The reset link expires after 30 minutes. If you "
        "use single sign-on, reset the password with your identity provider instead.",
    },
    {
        "id": "KB-104",
        "title": "Billing cycle and invoices",
        "body": "Subscriptions bill monthly on the date you signed up. Invoices are available under "
        "Settings > Billing and are emailed to the billing contact. VAT is shown per line.",
    },
    {
        "id": "KB-105",
        "title": "Two-factor authentication",
        "body": "Enable 2FA under Settings > Security with any TOTP app. Keep your recovery codes safe: "
        "support cannot disable 2FA without identity verification.",
    },
    {
        "id": "KB-106",
        "title": "App crashes on start",
        "body": "Update to the latest version, clear the cache, then restart. If the app still crashes, "
        "send the log file from Help > Export logs to support.",
    },
    {
        "id": "KB-107",
        "title": "Cancel a subscription",
        "body": "Cancel any time under Settings > Billing. You keep access until the end of the paid period. "
        "Annual plans are refunded pro rata within the first 14 days.",
    },
    {
        "id": "KB-108",
        "title": "Warranty",
        "body": "Hardware has a 2-year limited warranty covering manufacturing defects. Accidental damage is "
        "not covered. Start a claim with your order number.",
    },
    {
        "id": "KB-109",
        "title": "Export your data",
        "body": "Settings > Privacy > Export creates a ZIP of your data within 24 hours and emails a download "
        "link valid for 7 days.",
    },
    {
        "id": "KB-110",
        "title": "Change delivery address",
        "body": "The delivery address can be changed until the order ships. After that, contact the carrier "
        "with the tracking number.",
    },
]

RESEARCH_DOCS = [
    {
        "url": "https://research.example.com/rag-evaluation",
        "title": "Evaluating retrieval-augmented generation",
        "body": "RAG systems are evaluated on retrieval (recall@k, MRR) and generation (faithfulness, answer "
        "relevance). LLM-as-judge correlates well with human ratings when rubrics are specific.",
    },
    {
        "url": "https://research.example.com/agent-observability",
        "title": "Observability for LLM agents",
        "body": "Agent traces should capture each model call, tool call and handoff as spans. Token usage and "
        "cost per span let teams find expensive steps. OpenTelemetry GenAI conventions standardise "
        "attribute names across vendors.",
    },
    {
        "url": "https://research.example.com/prompt-injection",
        "title": "Prompt injection defences",
        "body": "Indirect prompt injection hides instructions in retrieved content. Defences include input "
        "classifiers, tool permission scoping, and treating tool output as untrusted data.",
    },
    {
        "url": "https://research.example.com/llm-latency",
        "title": "Reducing LLM latency",
        "body": "Latency is dominated by output tokens. Streaming, smaller models for routing, prompt caching "
        "and parallel tool calls cut p95 latency by 30-60% in production agents.",
    },
    {
        "url": "https://research.example.com/mcp-overview",
        "title": "Model Context Protocol overview",
        "body": "MCP standardises how applications expose tools, resources and prompts to models. Servers run "
        "over stdio or streamable HTTP, and clients discover tools at runtime.",
    },
    {
        "url": "https://research.example.com/cost-control",
        "title": "Controlling LLM cost",
        "body": "Route easy requests to small models, cap max tokens, cache frequent answers and track cost per "
        "request. Most teams find 20% of flows produce 80% of spend.",
    },
    {
        "url": "https://research.example.com/guardrails",
        "title": "Guardrails in practice",
        "body": "Guardrails run before and after the model: PII redaction, topic restrictions, jailbreak "
        "detection and output validation. Measure block rates to tune false positives.",
    },
    {
        "url": "https://research.example.com/multi-agent",
        "title": "Multi-agent orchestration patterns",
        "body": "Common patterns are router-specialist, planner-executor and swarm handoffs. Each handoff adds "
        "latency and tokens, so keep agent count as low as the task allows.",
    },
]

_PRODUCTS = ["Aurora Laptop", "Nimbus Phone", "Pulse Earbuds", "Vista Monitor", "Orbit Tablet", "Echo Speaker"]
_PRICES = {
    "Aurora Laptop": 1299.0,
    "Nimbus Phone": 899.0,
    "Pulse Earbuds": 149.0,
    "Vista Monitor": 349.0,
    "Orbit Tablet": 599.0,
    "Echo Speaker": 99.0,
}
_REGIONS = ["EMEA", "North America", "APAC", "LATAM"]
_CHANNELS = ["web", "mobile", "partner"]


def build_orders() -> dict[str, dict]:
    rng = random.Random(7)
    orders = {}
    for i in range(1001, 1061):
        product = rng.choice(_PRODUCTS)
        placed = TODAY - timedelta(days=rng.randint(1, 75))
        status = rng.choices(["delivered", "shipped", "processing", "cancelled"], [6, 2, 1, 1])[0]
        delivered = placed + timedelta(days=rng.randint(2, 6)) if status == "delivered" else None
        orders[f"ORD-{i}"] = {
            "order_id": f"ORD-{i}",
            "product": product,
            "amount": _PRICES[product],
            "status": status,
            "placed_on": placed.isoformat(),
            "delivered_on": delivered.isoformat() if delivered else None,
        }
    return orders


def build_sales_db() -> sqlite3.Connection:
    rng = random.Random(11)
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.execute(
        "CREATE TABLE sales (id INTEGER PRIMARY KEY, order_date TEXT, region TEXT, product TEXT, "
        "channel TEXT, units INTEGER, revenue REAL)"
    )
    rows = []
    for i in range(1, 801):
        product = rng.choice(_PRODUCTS)
        units = rng.randint(1, 4)
        day = TODAY - timedelta(days=rng.randint(0, 270))
        rows.append(
            (
                i,
                day.isoformat(),
                rng.choice(_REGIONS),
                product,
                rng.choice(_CHANNELS),
                units,
                round(_PRICES[product] * units * rng.uniform(0.85, 1.0), 2),
            )
        )
    conn.executemany("INSERT INTO sales VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
    conn.commit()
    return conn


def keyword_score(query: str, text: str) -> int:
    words = {w.strip(".!'\"") for w in query.lower().replace("?", " ").replace(",", " ").split() if len(w) > 3}
    hay = text.lower()
    return sum(1 for w in words if w in hay)


def rank(query: str, title: str, body: str) -> int:
    """Keyword match with title hits counting double, so 'app crashes' finds 'App crashes on start'."""
    return 2 * keyword_score(query, title) + keyword_score(query, body)
