"""Lightweight thread-safe in-process telemetry collector for H-015."""

from __future__ import annotations

import datetime as dt
import math
import sqlite3
import threading
from collections import deque
from typing import Any

_LOCK = threading.Lock()
_LATENCIES_MS: deque[int] = deque(maxlen=500)
_STARTED_AT = dt.datetime.now(dt.timezone.utc)


def record_latency_ms(elapsed_ms: int) -> None:
    """Record a measured HTTP/stream handling latency in integer milliseconds."""
    if elapsed_ms < 0:
        return
    with _LOCK:
        _LATENCIES_MS.append(int(elapsed_ms))


def _percentile(sorted_vals: list[int], pct: float) -> int:
    if not sorted_vals:
        return 0
    idx = max(0, min(len(sorted_vals) - 1, math.ceil(pct * len(sorted_vals)) - 1))
    return int(sorted_vals[idx])


def build_telemetry_payload(conn: sqlite3.Connection) -> dict[str, Any]:
    """Return an H-015 telemetry summary from real event_log counts and measured latencies."""
    now = dt.datetime.now(dt.timezone.utc)
    row = conn.execute(
        "SELECT COUNT(*), MIN(occurred_at), MAX(occurred_at) FROM event_log"
    ).fetchone()
    events_sent = int(row[0] or 0) if row else 0
    window_start = str(row[1]) if row and row[1] else _STARTED_AT.strftime("%Y-%m-%dT%H:%M:%SZ")
    window_end = str(row[2]) if row and row[2] else now.strftime("%Y-%m-%dT%H:%M:%SZ")

    payload: dict[str, Any] = {
        "schema_version": "1.0.0",
        "measured_by": "stratum-api",
        "window_start": window_start,
        "window_end": window_end,
        "events_sent": events_sent,
    }
    with _LOCK:
        samples = sorted(_LATENCIES_MS)
    if samples:
        payload["latency_ms_p50"] = _percentile(samples, 0.50)
        payload["latency_ms_p95"] = _percentile(samples, 0.95)
    return payload
