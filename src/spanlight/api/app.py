"""Spanlight query API: the dashboard's only backend."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from spanlight.api import insights, queries
from spanlight.api.db import Db
from spanlight.common.config import get_settings

Window = Literal["15m", "1h", "6h", "24h", "7d"]
Outcome = Literal["success", "failed", "blocked"]
Sort = Literal["recent", "slowest", "costliest"]


def create_app(db: Db | None = None) -> FastAPI:
    settings = get_settings()
    db = db or Db(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await run_in_threadpool(db.ensure_schema)
        yield

    api = FastAPI(title="Spanlight API", version="0.1.0", lifespan=lifespan)
    api.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"])

    def ready() -> None:
        if not db.has_table("otel_traces"):
            raise HTTPException(503, "No traces yet: the collector creates otel_traces on its first export.")

    @api.get("/api/health")
    def health():
        try:
            db.one("SELECT 1 AS ok")
            return {"status": "ok", "clickhouse": "up", "traces_table": db.has_table("otel_traces")}
        except Exception as e:  # noqa: BLE001
            raise HTTPException(503, f"ClickHouse unavailable: {e}") from e

    @api.get("/api/services")
    def services(window: Window = "1h"):
        ready()
        return queries.services(db, window)

    @api.get("/api/overview")
    def overview(window: Window = "1h", service: str | None = None):
        ready()
        return queries.overview(db, window, service)

    @api.get("/api/timeseries")
    def timeseries(window: Window = "1h", service: str | None = None):
        ready()
        return queries.timeseries(db, window, service)

    @api.get("/api/models")
    def models(window: Window = "1h", service: str | None = None):
        ready()
        return queries.models(db, window, service)

    @api.get("/api/agents")
    def agents(window: Window = "1h", service: str | None = None):
        ready()
        return {"agents": queries.agents(db, window, service), "tools": queries.tools(db, window, service)}

    @api.get("/api/guardrails")
    def guardrails(window: Window = "1h", service: str | None = None):
        ready()
        return queries.guardrails(db, window, service)

    @api.get("/api/topology")
    def topology(window: Window = "1h", service: str | None = None):
        ready()
        return queries.topology(db, window, service)

    @api.get("/api/traces")
    def traces(
        window: Window = "1h",
        service: str | None = None,
        outcome: Outcome | None = None,
        q: str | None = Query(None, max_length=200),
        min_ms: int = Query(0, ge=0),
        sort: Sort = "recent",
        limit: int = Query(100, ge=1, le=500),
    ):
        ready()
        return queries.traces(db, window, service, outcome, q, min_ms, sort, limit)

    @api.get("/api/traces/{trace_id}")
    def trace(trace_id: str):
        ready()
        if not (len(trace_id) == 32 and all(c in "0123456789abcdef" for c in trace_id)):
            raise HTTPException(400, "trace id must be 32 hex characters")
        detail = queries.trace_detail(db, trace_id)
        if not detail["spans"]:
            raise HTTPException(404, "trace not found (it may still be in the collector's batch)")
        return detail

    @api.get("/api/quality")
    def quality(window: Window = "1h", service: str | None = None):
        return queries.eval_summary(db, window, service)

    @api.get("/api/system")
    def system(window: Window = "1h"):
        return queries.system(db, window)

    @api.get("/api/insights")
    async def ops_insights(window: Window = "1h", service: str | None = None):
        await run_in_threadpool(ready)
        return await insights.briefing(db, settings, window, service)

    # Serve the built dashboard from the same origin when it is present (Docker image).
    static = Path(os.getenv("SPANLIGHT_DASHBOARD_DIR", "dashboard/dist")).resolve()
    if static.is_dir():
        api.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

        @api.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            file = (static / path).resolve()
            if path and file.is_file() and file.is_relative_to(static):
                return FileResponse(file)
            return FileResponse(static / "index.html")

    return api


def main() -> None:
    import uvicorn

    uvicorn.run(create_app(), host="0.0.0.0", port=int(os.getenv("PORT", "8080")))


if __name__ == "__main__":
    main()
