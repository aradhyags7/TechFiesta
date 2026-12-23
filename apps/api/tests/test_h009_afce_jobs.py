"""Tests for H-009 Stage A: POST /analysis/afce and GET /analysis/afce/{run_id} status."""

from __future__ import annotations

import io
import json
import pathlib

from stratum_api.app import create_wsgi_app
from stratum_api.database import apply_migrations, connect
from stratum_api.middleware.auth import TestAuthProvider


def _call(app, method: str, path: str, body: dict | None = None, headers: dict[str, str] | None = None):
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    captured: dict[str, object] = {}

    def start_response(status: str, hdrs: list[tuple[str, str]]) -> None:
        captured["status"] = int(status.split()[0])

    env = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": "",
        "CONTENT_LENGTH": str(len(raw)),
        "wsgi.input": io.BytesIO(raw),
    }
    for k, v in (headers or {}).items():
        env["HTTP_" + k.upper().replace("-", "_")] = v
    data = b"".join(app(env, start_response))
    return int(captured["status"]), json.loads(data.decode("utf-8"))  # type: ignore[arg-type]


def test_afce_submit_idempotency_conflict_and_status_lifecycle(tmp_path: pathlib.Path) -> None:
    conn = connect(tmp_path / "h009.db")
    apply_migrations(conn)
    app = create_wsgi_app(conn, TestAuthProvider(), max_polls=0)
    hdrs = {"X-Test-Reviewer-Id": "analyst-1"}
    req = {
        "schema_version": "1.0.0",
        "run_id": "RUN-1",
        "snapshot_id": "SNAP-1",
        "ring_id": "RING-1",
        "seed_transaction_ids": ["TX-1"],
        "max_states": 100,
    }

    # Unauthenticated -> 401
    st, err = _call(app, "POST", "/api/v1/analysis/afce", body=req)
    assert st == 401 and err["request_id"].startswith("req-")

    # First submission -> 202 queued
    st, body = _call(app, "POST", "/api/v1/analysis/afce", body=req, headers=hdrs)
    assert st == 202 and body["run_id"] == "RUN-1" and body["status"] == "queued"

    # Identical retry -> 202 idempotent
    st, retry = _call(app, "POST", "/api/v1/analysis/afce", body=req, headers=hdrs)
    assert st == 202 and retry["status"] == "queued"

    # Conflicting payload -> 409
    bad_req = {**req, "max_states": 999}
    st, conflict = _call(app, "POST", "/api/v1/analysis/afce", body=bad_req, headers=hdrs)
    assert st == 409 and conflict["code"] == "conflict" and conflict["request_id"].startswith("req-")

    # GET status: queued -> 202
    st, status_q = _call(app, "GET", "/api/v1/analysis/afce/RUN-1", headers=hdrs)
    assert st == 202 and status_q["status"] == "queued"

    # Transition to running -> 202
    with conn:
        conn.execute("UPDATE worker_jobs SET state='running' WHERE job_id='RUN-1'")
    st, status_r = _call(app, "GET", "/api/v1/analysis/afce/RUN-1", headers=hdrs)
    assert st == 202 and status_r["status"] == "running"

    # Transition to failed -> 200 with structured error
    with conn:
        conn.execute("UPDATE worker_jobs SET state='failed', error_message='engine timeout' WHERE job_id='RUN-1'")
    st, status_f = _call(app, "GET", "/api/v1/analysis/afce/RUN-1", headers=hdrs)
    assert st == 200 and status_f["status"] == "failed" and status_f["error"]["message"] == "engine timeout"

    # Unknown run -> 404
    st, _ = _call(app, "GET", "/api/v1/analysis/afce/NO-SUCH-RUN", headers=hdrs)
    assert st == 404
    conn.close()
