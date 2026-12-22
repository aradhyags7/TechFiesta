"""Integration tests: SQLiteEventPublisher -> shared SQLite DB -> WSGI SSE stream."""

from __future__ import annotations

import pathlib

from stratum_api.database import apply_migrations, connect
from stratum_api.middleware.auth import TestAuthProvider
from stratum_api.realtime.event_publisher import SQLiteEventPublisher
from stratum_api.realtime.event_store import EventStore
from stratum_api.realtime.wsgi_sse import make_sse_wsgi_app


def _call_wsgi(
    app,
    *,
    method: str = "GET",
    path: str = "/api/v1/events",
    query: str = "",
    headers: dict[str, str] | None = None,
) -> tuple[str, list[tuple[str, str]], list[bytes]]:
    captured: dict[str, object] = {}

    def start_response(status: str, resp_headers: list[tuple[str, str]]) -> None:
        captured["status"] = status
        captured["headers"] = resp_headers

    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": query,
    }
    for k, v in (headers or {}).items():
        environ["HTTP_" + k.upper().replace("-", "_")] = v

    chunks = list(app(environ, start_response))
    return str(captured["status"]), list(captured["headers"]), chunks  # type: ignore[arg-type]


def test_worker_publisher_to_live_wsgi_sse_across_connections(tmp_path: pathlib.Path) -> None:
    db_path = tmp_path / "shared.db"

    # Worker connection publishes events
    worker_conn = connect(db_path)
    apply_migrations(worker_conn)
    worker_store = EventStore(worker_conn)
    gen = worker_store.create_generation(run_id="run-1")
    pub = SQLiteEventPublisher(worker_store)

    eid1, created1 = pub.publish(
        event_type="transactions.ingested",
        generation=gen,
        run_id="run-1",
        subject="snap-1",
        occurred_at="2026-01-15T00:00:00Z",
    )
    assert created1 is True
    # Duplicate identical publish is idempotent
    eid1_dup, created1_dup = pub.publish(
        event_type="transactions.ingested",
        generation=gen,
        run_id="run-1",
        subject="snap-1",
        occurred_at="2026-01-15T00:00:00Z",
    )
    assert eid1_dup == eid1 and created1_dup is False

    eid2, created2 = pub.publish(
        event_type="analysis.completed",
        generation=gen,
        run_id="run-1",
        subject="run-1",
        occurred_at="2026-01-15T00:01:00Z",
    )
    assert created2 is True
    worker_conn.close()

    # Separate API connection streams SSE
    api_conn = connect(db_path)
    app = make_sse_wsgi_app(EventStore(api_conn), TestAuthProvider())

    status, _, _ = _call_wsgi(app, query=f"generation={gen}")
    assert status == "401 Unauthorized"

    status, hdrs, chunks = _call_wsgi(
        app,
        query=f"generation={gen}",
        headers={"X-Test-Reviewer-Id": "analyst-1"},
    )
    assert status == "200 OK"
    assert any("text/event-stream" in v for k, v in hdrs if k.lower() == "content-type")
    # Real streaming chunks: 2 events + 1 heartbeat
    assert len(chunks) == 3
    text = b"".join(chunks).decode("utf-8")
    assert f"id: {eid1}" in text and f"id: {eid2}" in text
    assert text.endswith(": keepalive\n\n")

    # Reconnect with Last-Event-ID
    status, _, replay_chunks = _call_wsgi(
        app,
        query=f"generation={gen}",
        headers={"X-Test-Reviewer-Id": "analyst-1", "Last-Event-ID": eid1},
    )
    assert status == "200 OK"
    replay_text = b"".join(replay_chunks).decode("utf-8")
    assert f"id: {eid1}" not in replay_text
    assert f"id: {eid2}" in replay_text
    api_conn.close()
