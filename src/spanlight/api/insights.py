"""Ops copilot: turn the dashboard numbers into a short on-call briefing.

Detection is deterministic rules over the current window vs the previous one, so a finding
always points at a number you can check. A language model, when configured, only writes the
narrative around those findings. It never invents the findings.
"""

from __future__ import annotations

import json
from typing import Any

from spanlight.api import queries as q
from spanlight.api.db import Db
from spanlight.common.config import Settings

SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}


def _pct_change(cur: float | None, prev: float | None) -> float | None:
    if cur is None or not prev:
        return None
    return (cur - prev) / prev * 100


def detect(db: Db, window: str, service: str | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    ov = q.overview(db, window, service)
    cur, prev = ov["current"], ov["previous"]
    findings: list[dict[str, Any]] = []

    def add(severity: str, title: str, detail: str, suggestion: str, page: str, **link: Any) -> None:
        findings.append(
            {
                "severity": severity,
                "title": title,
                "detail": detail,
                "suggestion": suggestion,
                "link": {"page": page, **link},
            }
        )

    if not cur["requests"]:
        return [], ov

    # Services against their SLOs
    for s in q.services(db, window):
        if service and s["service"] != service:
            continue
        if s["health"] in ("critical", "warning"):
            slo_p95 = q.slo_p95_ms(s["service"])
            failing = s["success_rate"] is not None and s["success_rate"] < q.SLO_SUCCESS * 100
            add(
                "critical" if s["health"] == "critical" else "warning",
                f"{s['service']} is {s['health']}",
                f"Success {s['success_rate']}% (SLO {q.SLO_SUCCESS * 100:.0f}%), p95 {s['p95_ms']:.0f} ms "
                f"(SLO {slo_p95:.0f} ms), error budget burning at {s['burn_rate']}x.",
                "Open the failed traces for this service and check which span fails first."
                if failing
                else "Open the slowest traces and find the longest span in the waterfall.",
                "traces",
                service=s["service"],
                **({"outcome": "failed"} if failing else {"sort": "slowest"}),
            )

    # Whole-scope regressions
    if cur["success_rate"] is not None and prev["success_rate"] is not None:
        drop = prev["success_rate"] - cur["success_rate"]
        if drop >= 2:
            add(
                "warning",
                "Success rate dropped",
                f"{cur['success_rate']}% now vs {prev['success_rate']}% in the previous {window}.",
                "Compare models and tools below to find the component that started failing.",
                "overview",
            )
    change = _pct_change(cur["p95_ms"], prev["p95_ms"])
    if change is not None and change >= 30 and cur["p95_ms"] - prev["p95_ms"] >= 500:
        add(
            "warning",
            "Latency regression",
            f"p95 is {cur['p95_ms']:.0f} ms, up {change:.0f}% from {prev['p95_ms']:.0f} ms.",
            "Sort traces by slowest and look for the longest span in the waterfall.",
            "traces",
            sort="slowest",
        )

    # Models
    prev_models = {m["model"]: m for m in q.models(db, window, service, previous=True)}
    models = q.models(db, window, service)
    for m in models:
        p = prev_models.get(m["model"])
        if m["calls"] >= 10 and m["error_rate"] >= 5:
            was = f" (was {p['error_rate']}%)" if p else ""
            add(
                "critical" if m["error_rate"] >= 15 else "warning",
                f"{m['model']} is failing",
                f"{m['error_rate']}% of {m['calls']} calls failed{was}.",
                "Likely a provider-side problem (rate limits or outage). Add a fallback model or raise retry backoff.",
                "models",
            )
        if p and p["p95_ms"] and m["p95_ms"] > 1.5 * p["p95_ms"] and m["p95_ms"] - p["p95_ms"] > 500:
            add(
                "warning",
                f"{m['model']} got slower",
                f"p95 {m['p95_ms']:.0f} ms vs {p['p95_ms']:.0f} ms in the previous {window}.",
                "Check the provider status page; consider routing latency-sensitive agents elsewhere.",
                "models",
            )
    total_cost = sum(m["cost_usd"] for m in models)
    if total_cost > 0 and models and models[0]["cost_usd"] / total_cost > 0.5:
        top = models[0]
        add(
            "info",
            f"{top['model']} drives {100 * top['cost_usd'] / total_cost:.0f}% of spend",
            f"${top['cost_usd']:.4f} across {top['calls']} calls (${top['cost_per_call']:.5f} per call).",
            "If the agents using it do routing or extraction, a smaller model is usually enough.",
            "models",
        )

    # Tools
    prev_tools = {t["tool"]: t for t in q.tools(db, window, service, previous=True)}
    for t in q.tools(db, window, service):
        p = prev_tools.get(t["tool"])
        if t["calls"] >= 10 and t["error_rate"] >= 5 and (not p or t["error_rate"] > p["error_rate"] + 2):
            add(
                "warning",
                f"Tool {t['tool']} is erroring",
                f"{t['error_rate']}% of {t['calls']} calls failed. Example: {t['sample_error'] or 'n/a'}.",
                "Agents recover by answering without the data, which shows up as lower groundedness.",
                "agents",
            )

    # Cost, guardrails, quality
    change = _pct_change(cur["cost_per_request"], prev["cost_per_request"])
    if change is not None and change >= 25:
        add(
            "warning",
            "Cost per request is up",
            f"${cur['cost_per_request']:.5f} vs ${prev['cost_per_request']:.5f} (+{change:.0f}%).",
            "Look for extra retries or longer tool loops in the costliest traces.",
            "traces",
            sort="costliest",
        )
    if (cur["block_rate"] or 0) >= 3 and (cur["block_rate"] or 0) >= 2 * (prev["block_rate"] or 0):
        add(
            "warning",
            "Guardrail blocks spiked",
            f"{cur['block_rate']}% of requests blocked vs {prev['block_rate'] or 0}% before.",
            "Either an abuse attempt or a false-positive regression. Read a few blocked traces to tell which.",
            "traces",
            outcome="blocked",
        )
    quality = ov["quality"]
    if quality["pass_rate"] is not None and quality["evaluated"] >= 10 and quality["pass_rate"] < 85:
        weakest = min(quality["criteria"].items(), key=lambda kv: kv[1] or 5)
        add(
            "warning",
            "Answer quality below target",
            f"{quality['pass_rate']}% of {quality['evaluated']} judged answers passed; weakest criterion is "
            f"{weakest[0]} ({weakest[1]}/5).",
            "Low groundedness usually means an agent answered without calling its tools.",
            "quality",
        )

    findings.sort(key=lambda f: SEVERITY_ORDER[f["severity"]])
    return findings, ov


def _template(window: str, ov: dict[str, Any], findings: list[dict[str, Any]]) -> str:
    cur = ov["current"]
    if not cur["requests"]:
        return f"No requests in the last {window}. Start the load generator or send a request to an agent."
    head = (
        f"Last {window}: {cur['requests']:,} requests, {cur['success_rate']}% successful, "
        f"p95 {cur['p95_ms']:.0f} ms, ${cur['cost_usd']:.4f} spent."
    )
    serious = [f for f in findings if f["severity"] != "info"]
    if not serious:
        return head + " Nothing needs attention right now."
    first = serious[0]
    more = f" {len(serious) - 1} more issue(s) below." if len(serious) > 1 else ""
    return f"{head} Top issue: {first['title']}. {first['detail']} Next step: {first['suggestion']}{more}"


async def briefing(db: Db, settings: Settings, window: str, service: str | None) -> dict[str, Any]:
    findings, ov = detect(db, window, service)
    summary, generated_by = _template(window, ov, findings), "rules"
    if settings.uses_real_llm and findings:
        from spanlight.llm.openai_compat import OpenAICompatLLM

        llm = OpenAICompatLLM(settings.llm_base_url, settings.llm_api_key)
        prompt = (
            "You are an SRE writing a hand-over note for the on-call engineer of an LLM agent platform. "
            "Using ONLY the JSON below, write at most 100 words: what is wrong, how bad, and the first thing "
            "to check. No headings, no speculation beyond the data.\n\n"
            + json.dumps({"window": window, "kpis": ov["current"], "previous": ov["previous"], "findings": findings})
        )
        try:
            resp = await llm.chat(settings.default_model, [{"role": "user", "content": prompt}], [])
            if resp.content:
                summary, generated_by = resp.content.strip(), resp.model
        except Exception:  # noqa: BLE001 - the rule-based summary is a fine fallback
            pass
    return {
        "window": window,
        "service": service,
        "summary": summary,
        "generated_by": generated_by,
        "findings": findings,
    }
