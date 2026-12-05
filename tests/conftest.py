import os

# Must be set before the tool server module is imported: no sleeps, no random tool failures.
os.environ["SPANLIGHT_SIM_SPEED"] = "0"
os.environ["SPANLIGHT_TOOL_FAILURES"] = "off"
os.environ["SPANLIGHT_OTEL_DISABLED"] = "1"

import pytest  # noqa: E402
from opentelemetry.sdk.trace.export import SimpleSpanProcessor  # noqa: E402
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter  # noqa: E402

from spanlight.common.telemetry import setup_tracing  # noqa: E402

EXPORTER = InMemorySpanExporter()
setup_tracing("test-service", processor=SimpleSpanProcessor(EXPORTER))


@pytest.fixture
def spans():
    EXPORTER.clear()
    yield EXPORTER
    EXPORTER.clear()


@pytest.fixture
def tools():
    from spanlight.agents.mcp_tools import McpTools
    from spanlight.tools.server import mcp

    return McpTools(mcp)
