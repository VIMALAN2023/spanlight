"""MCP tool server shared by the demo agents (streamable HTTP).

The MCP SDK already wraps every `tools/call` in a SERVER span and continues the caller's
trace from the W3C `traceparent` in `_meta`, so a tool call shows up in the same trace as
the agent that made it. We add the realistic parts: latency, occasional failures, and a
read-only guard on SQL.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
from datetime import date

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from spanlight.common.telemetry import setup_tracing
from spanlight.tools import data

SPEED = float(os.getenv("SPANLIGHT_SIM_SPEED", "1.0"))
FAILURES = os.getenv("SPANLIGHT_TOOL_FAILURES", "on") != "off"
_rng = random.Random()

ORDERS = data.build_orders()
SALES = data.build_sales_db()

mcp = MCPServer(name="spanlight-toolbox", instructions="Demo tools for the Spanlight sample agents.")


async def _work(low_ms: int, high_ms: int, fail_rate: float = 0.0, what: str = "upstream") -> None:
    if SPEED > 0:
        await asyncio.sleep(_rng.uniform(low_ms, high_ms) / 1000 / SPEED)
    if FAILURES and _rng.random() < fail_rate:
        raise ToolError(f"{what} timed out")


# ---- support desk -------------------------------------------------------------------


@mcp.tool()
async def search_kb(query: str) -> str:
    """Search the help-centre knowledge base for articles about policies, billing, accounts and devices."""
    await _work(60, 220)
    ranked = sorted(data.KB_ARTICLES, key=lambda a: data.rank(query, a["title"], a["body"]), reverse=True)
    return json.dumps({"articles": ranked[:2]})


@mcp.tool()
async def get_order(order_id: str) -> str:
    """Look up an order by id (ORD-1234): product, amount, status and delivery date."""
    await _work(80, 350, fail_rate=0.03, what="order service")
    order = ORDERS.get(order_id.upper())
    if order is None:
        raise ToolError(f"order {order_id} not found")
    return json.dumps(order)


@mcp.tool()
async def create_refund(order_id: str, reason: str) -> str:
    """Request a refund for a delivered order. Only allowed within 30 days of delivery."""
    await _work(150, 500, fail_rate=0.02, what="payments API")
    order = ORDERS.get(order_id.upper())
    if order is None:
        raise ToolError(f"order {order_id} not found")
    if order["status"] != "delivered":
        return json.dumps({"approved": False, "reason": f"order is {order['status']}, not delivered"})
    age = (data.TODAY - date.fromisoformat(order["delivered_on"])).days
    if age > 30:
        return json.dumps({"approved": False, "reason": f"delivered {age} days ago, outside the 30-day window"})
    return json.dumps({"approved": True, "refund_amount": order["amount"], "eta_business_days": 5})


# ---- research assistant -------------------------------------------------------------


@mcp.tool()
async def web_search(query: str) -> str:
    """Search the research library. Returns titles, URLs and snippets."""
    await _work(200, 900, fail_rate=0.02, what="search provider")
    ranked = sorted(data.RESEARCH_DOCS, key=lambda d: data.rank(query, d["title"], d["body"]), reverse=True)
    return json.dumps(
        {"results": [{"title": d["title"], "url": d["url"], "snippet": d["body"][:90]} for d in ranked[:3]]}
    )


@mcp.tool()
async def fetch_page(url: str) -> str:
    """Fetch the full text of a page returned by web_search."""
    await _work(250, 1400, fail_rate=0.04, what="page fetch")
    for d in data.RESEARCH_DOCS:
        if d["url"] == url:
            return json.dumps({"url": url, "title": d["title"], "text": d["body"]})
    raise ToolError(f"404 for {url}")


# ---- data analyst -------------------------------------------------------------------


@mcp.tool()
async def describe_tables() -> str:
    """List the tables and columns available to run_sql."""
    await _work(20, 60)
    cols = [r[1] for r in SALES.execute("PRAGMA table_info(sales)").fetchall()]
    return json.dumps({"tables": {"sales": cols}})


@mcp.tool()
async def run_sql(sql: str) -> str:
    """Run a read-only SQL query (SQLite dialect) against the sales database. Max 50 rows."""
    await _work(40, 300)
    if not sql.lstrip().lower().startswith(("select", "with")):
        raise ToolError("only read-only SELECT queries are allowed")
    try:
        cur = SALES.execute(sql)
    except Exception as e:  # sqlite3.Error and friends: report to the model, don't crash
        raise ToolError(f"SQL error: {e}") from e
    cols = [c[0] for c in cur.description or []]
    rows = cur.fetchmany(50)
    return json.dumps({"columns": cols, "rows": rows})


def main() -> None:
    setup_tracing("toolbox-mcp")
    port = int(os.getenv("PORT", "8100"))
    mcp.run("streamable-http", host="0.0.0.0", port=port, stateless_http=True, json_response=True)


if __name__ == "__main__":
    main()
