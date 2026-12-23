"""Integration tests for persistent EventStore and SSE replay endpoint."""

from __future__ import annotations

import pathlib

import pytest

from stratum_api.database import DuplicateRecordError, apply_migrations, connect
from stratum_api.middleware.auth import TestAuthProvider
from stratum_api.realtime.event_store import EventStore
from stratum_api.realtime.sse import SSEReplayEndpoint, format_sse_heartbeat


def _env(event_id: str, event_type: str, generation: int, run_id: str = "run-1") -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "event_id": event_id,
        "event_type": event_type,
        "generation": generation,
        "subject": "case-1",
        "occurred_at": "2026-01-15T00:00:00Z",
        "run_id": run_id,
        "payload": {},
    }


def test_event_store_generations_ordering_and_restart(tmp_path: pathlib.Path) -> None:
    db_path = tmp_path / "events.db"
    conn = connect(db_path)
    apply_migrations(conn)
    store = EventStore(conn)

    g1 = store.create_generation(run_id="run-1")
    g2 = store.create_generation(run_id="run-1")
    assert g2 > g1

    for i, et in enumerate(
        ["transactions.ingested", "networks.candidate", "analysis.completed", "investigations.created"],
        start=1,
    ):
        store.append(_env(f"ev-{i}", et, g1))

    with pytest.raises(DuplicateRecordError):
        store.append(_env("ev-1", "transactions.ingested", g1))

    with pytest.raises(ValueError):
        store.append(_env("ev-bad", "unknown.type", g1))
    conn.close()

    # Restart and replay from Last-Event-ID
    conn2 = connect(db_path)
    store2 = EventStore(conn2)
    endpoint = SSEReplayEndpoint(store2, TestAuthProvider())

    status, _, _ = endpoint.stream(generation=g1, headers={})
    assert status == 401

    status, hdrs, body = endpoint.stream(
        generation=g1,
        headers={"X-Test-Reviewer-Id": "analyst-1", "Last-Event-ID": "ev-2"},
    )
    assert status == 200
    assert hdrs["Content-Type"] == "text/event-stream"
    assert "id: ev-1" not in body
    assert "id: ev-3" in body and "event: analysis.completed" in body
    assert "id: ev-4" in body and "event: investigations.created" in body
    assert body.endswith(format_sse_heartbeat())
    conn2.close()
