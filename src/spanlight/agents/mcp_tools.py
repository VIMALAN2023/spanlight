"""Tool execution over MCP.

Trace context travels to the tool server inside the request's `_meta` (the MCP SDK does
this for us), so tool server spans join the agent's trace.

Each call opens its own short-lived client. The tool server is stateless streamable HTTP,
so this costs one extra round trip but means a restarted tool server never leaves an agent
holding a dead session, and no connection is shared across asyncio tasks.
"""

from __future__ import annotations

from typing import Any

from mcp import Client

from spanlight.llm.base import ToolSpec


class McpTools:
    def __init__(self, server: Any) -> None:
        """`server` is a streamable-HTTP URL, or an MCPServer instance for in-process tests."""
        self._server = server
        self._specs: dict[str, ToolSpec] | None = None

    async def specs(self) -> dict[str, ToolSpec]:
        if self._specs is None:
            async with Client(self._server) as client:
                listed = await client.list_tools()
            self._specs = {
                t.name: ToolSpec(t.name, t.description or "", t.input_schema or {"type": "object"})
                for t in listed.tools
            }
        return self._specs

    async def call(self, name: str, arguments: dict) -> tuple[str, bool]:
        async with Client(self._server) as client:
            result = await client.call_tool(name, arguments)
        text = "\n".join(getattr(block, "text", "") for block in result.content)
        return text, bool(result.is_error)

    async def close(self) -> None:
        return None
