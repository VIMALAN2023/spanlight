"""HTTP service for one demo agent app (`SPANLIGHT_APP=support-desk|research-assistant|data-analyst`)."""

from __future__ import annotations

import os
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from spanlight.agents.apps import APPS
from spanlight.agents.mcp_tools import McpTools
from spanlight.agents.runtime import Runtime
from spanlight.common.config import get_settings
from spanlight.common.telemetry import setup_tracing
from spanlight.llm import build_llm, chaos


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = None
    user_id: str = "anonymous"


class ChaosRequest(BaseModel):
    model: str = "*"
    error_rate: float = Field(0.3, ge=0, le=1)
    extra_latency_ms: int = Field(0, ge=0, le=60_000)
    duration_s: float = Field(180, gt=0, le=3600)


def create_app(app_name: str | None = None, *, tools: McpTools | None = None) -> FastAPI:
    settings = get_settings()
    app_name = app_name or os.getenv("SPANLIGHT_APP", "support-desk")
    if app_name not in APPS:
        raise ValueError(f"unknown app {app_name!r}; choose one of {sorted(APPS)}")
    spec = APPS[app_name]
    executor = tools or McpTools(settings.tools_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        setup_tracing(app_name)
        yield
        await executor.close()

    api = FastAPI(title=f"Spanlight demo agent: {spec.title}", lifespan=lifespan)
    runtime = Runtime(spec, build_llm(settings), executor, settings)

    @api.get("/health")
    async def health():
        return {"status": "ok", "app": app_name, "provider": settings.llm_provider}

    @api.get("/info")
    async def info():
        return {
            "app": app_name,
            "title": spec.title,
            "entry": spec.entry,
            "agents": {
                n: {"model": runtime._model(a), "tools": a.tools, "handoffs": a.handoffs}
                for n, a in spec.agents.items()
            },
            "guardrails": {
                "input": [g.name for g in spec.input_guards],
                "output": [g.name for g in spec.output_guards],
            },
        }

    @api.post("/chat")
    async def chat(req: ChatRequest):
        result = await runtime.run(req.message, session_id=req.session_id or uuid.uuid4().hex, user_id=req.user_id)
        return result.__dict__

    @api.post("/chaos")
    async def start_chaos(req: ChaosRequest):
        if settings.llm_provider != "simulated":
            raise HTTPException(400, "fault injection only applies to the simulated model")
        f = chaos.inject(req.model, req.error_rate, req.extra_latency_ms, req.duration_s)
        return {"active": [f.__dict__ for f in chaos.active()], "added": f.__dict__}

    @api.delete("/chaos")
    async def stop_chaos():
        chaos.clear()
        return {"active": []}

    return api


def main() -> None:
    import uvicorn

    uvicorn.run(create_app(), host="0.0.0.0", port=int(os.getenv("PORT", "8000")))


if __name__ == "__main__":
    main()
