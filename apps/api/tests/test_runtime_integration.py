"""Runtime integration tests: unified WSGI app, auth enforcement, and live SSE tailing."""

from __future__ import annotations

import io
import json
import pathlib
import threading
import time

from stratum_api.app import create_wsgi_app
from stratum_api.database import apply_migrations, connect
from stratum_api.database.repositories import LineageRepository
from stratum_api.middleware.auth import TestAuthProvider
from stratum_api.realtime.event_publisher import SQLiteEventPublisher
from stratum_api.realtime.event_store import EventStore


def _call(app, method: str, path: str, query: str = "", headers: dict[str, str] | None = None, body: bytes = b""):
    captured: dict[str, object] = {}

    def start_response(status: str, hdrs: list[tuple[str, str]]) -> None:
        captured["status"] = status
        captured["headers"] = hdrs

    env = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": query,
        "CONTENT_LENGTH": str(len(body)),
        "wsgi.input": io.BytesIO(body),
    }
    for k, v in (headers or {}).items():
        env["HTTP_" + k.upper().replace("-", "_")] = v
    it = app(env, start_response)
    return str(captured["status"]), it


def test_unified_app_auth_and_live_sse_tailing(tmp_path: pathlib.Path) -> None:
    db_path = tmp_path / "runtime.db"
    conn = connect(db_path)
    apply_migrations(conn)
    repo = LineageRepository(conn)
    repo.create_dataset("ds-1", "2026-01-01T00:00:00Z")
    repo.create_snapshot("ds-1", "snap-1", "2026-01-14T23:59:59Z", "USD")
    repo.create_run("run-1", "ds-1", "snap-1", "USD", "completed", "2026-01-15T00:00:00Z")
    repo.create_case(
        case_id="case-1",
        dataset_id="ds-1",
        status="open",
        ring_ids=["ring-1"],
        evidence_ids=["ev-1"],
        created_at="2026-01-15T00:00:00Z",
        run_id="run-1",
    )
    gen = EventStore(conn).create_generation(run_id="run-1")
    SQLiteEventPublisher(EventStore(conn)).publish(
        event_type="analysis.completed",
        generation=gen,
        run_id="run-1",
        subject="run-1",
        occurred_at="2026-01-15T00:00:00Z",
    )

    app = create_wsgi_app(conn, TestAuthProvider(), poll_interval_seconds=0.05, max_polls=6)
    auth_hdr = {"X-Test-Reviewer-Id": "analyst-1"}

    # Auth enforced on read, feedback, and SSE
    assert _call(app, "GET", "/api/v1/cases")[0] == "401 Unauthorized"
    assert _call(app, "POST", "/api/v1/cases/case-1/feedback", body=b'{"decision":"approve"}')[0] == "401 Unauthorized"
    assert _call(app, "GET", "/api/v1/events", query=f"generation={gen}")[0] == "401 Unauthorized"

    # Authenticated read works
    st, it = _call(app, "GET", "/api/v1/cases/case-1", headers=auth_hdr)
    assert st == "200 OK"
    assert json.loads(b"".join(it).decode("utf-8"))["case_id"] == "case-1"

    # Start live SSE stream, then publish a new event from a separate connection
    st, stream = _call(app, "GET", "/api/v1/events", query=f"generation={gen}", headers=auth_hdr)
    assert st == "200 OK"

    def _publish_later() -> None:
        time.sleep(0.08)
        wconn = connect(db_path)
        SQLiteEventPublisher(EventStore(wconn)).publish(
            event_type="investigations.created",
            generation=gen,
            run_id="run-1",
            subject="case-1",
            occurred_at="2026-01-15T00:01:00Z",
        )
        wconn.close()

    t = threading.Thread(target=_publish_later, daemon=True)
    t.start()
    text = b"".join(stream).decode("utf-8")
    t.join(timeout=2.0)

    assert "event: analysis.completed" in text
    assert "event: investigations.created" in text
    assert text.count("event: analysis.completed") == 1
    assert text.count("event: investigations.created") == 1
    conn.close()
