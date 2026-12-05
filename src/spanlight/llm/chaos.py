"""Fault injection for the simulated model, so the dashboard has incidents to catch.

`POST /chaos` on an agent service (or the load generator's incident schedule) turns on
extra latency and errors for one model, or all of them, for a while.
"""

from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class Fault:
    model: str  # model name, or "*" for every model
    error_rate: float
    extra_latency_ms: int
    until: float


_faults: list[Fault] = []


def inject(model: str, error_rate: float, extra_latency_ms: int, duration_s: float) -> Fault:
    fault = Fault(model, max(0.0, min(error_rate, 1.0)), max(0, extra_latency_ms), time.time() + duration_s)
    _faults.append(fault)
    return fault


def clear() -> None:
    _faults.clear()


def active() -> list[Fault]:
    now = time.time()
    _faults[:] = [f for f in _faults if f.until > now]
    return list(_faults)


def for_model(model: str) -> tuple[float, int]:
    """Extra (error_rate, latency_ms) currently applied to `model`."""
    err, lat = 0.0, 0
    for f in active():
        if f.model in ("*", model):
            err = max(err, f.error_rate)
            lat += f.extra_latency_ms
    return err, lat
