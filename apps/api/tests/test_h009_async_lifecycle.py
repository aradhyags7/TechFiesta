"""H-009 Stage C: full async lifecycle integration test.

Exercises:
  POST /api/v1/analysis/afce -> 202 queued
  -> BackgroundJobWorker executes on its own SQLite connection
  -> GET /api/v1/analysis/afce/{run_id} -> 200 completed (or 200 failed + error)
"""

from __future__ import annotations

import io
import json
import pathlib
import sys
import time

from stratum_api.app import create_wsgi_app
from stratum_api.database import apply_migrations, connect
from stratum_api.middleware.auth import TestAuthProvider

_WORKER_SRC = str(pathlib.Path(__file__).resolve().parents[2] / "worker" / "src")
if _WORKER_SRC not in sys.path:
    sys.path.insert(0, _WORKER_SRC)

from stratum_worker.jobs.background import BackgroundJobWorker
from stratum_worker.jobs.runner import InvestigationRunner, RunnerExecutionError
from stratum_worker.models import InvestigationResult, WorkerJobRequest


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


class _TestLifecycleRunner(InvestigationRunner):
    def __init__(self, fail_runs: set[str]) -> None:
        self._fail_runs = fail_runs

    def run(self, request: WorkerJobRequest) -> InvestigationResult:
        if request.job_id in self._fail_runs:
            raise RunnerExecutionError("simulated engine failure")
        return InvestigationResult(
            job_id=request.job_id,
            run_id=request.job_id,
            dataset_id=request.dataset_id,
            dataset_version=request.dataset_version,
            snapshot_id=request.snapshot_id,
            artifact_refs=(f"sqlite://runs/{request.job_id}",),
        )


def test_full_async_afce_lifecycle(tmp_path: pathlib.Path) -> None:
    db = tmp_path / "h009_e2e.db"
    api_conn = connect(db)
    apply_migrations(api_conn)
    app = create_wsgi_app(api_conn, TestAuthProvider(), max_polls=0)
    hdrs = {"X-Test-Reviewer-Id": "analyst-1"}

    ok_req = {
        "schema_version": "1.0.0",
        "run_id": "RUN-OK",
        "snapshot_id": "SNAP-1",
        "ring_id": "RING-1",
        "seed_transaction_ids": ["TX-1"],
        "max_states": 100,
    }
    fail_req = {**ok_req, "run_id": "RUN-FAIL"}

    st1, b1 = _call(app, "POST", "/api/v1/analysis/afce", body=ok_req, headers=hdrs)
    st2, b2 = _call(app, "POST", "/api/v1/analysis/afce", body=fail_req, headers=hdrs)
    assert st1 == 202 and b1["status"] == "queued"
    assert st2 == 202 and b2["status"] == "queued"

    worker = BackgroundJobWorker(
        db_path=db,
        runner_factory=lambda _c: _TestLifecycleRunner({"RUN-FAIL"}),
        poll_interval_seconds=0.05,
    )
    worker.start()
    try:
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            s_ok, body_ok = _call(app, "GET", "/api/v1/analysis/afce/RUN-OK", headers=hdrs)
            s_fail, body_fail = _call(app, "GET", "/api/v1/analysis/afce/RUN-FAIL", headers=hdrs)
            if s_ok == 200 and s_fail == 200:
                break
            time.sleep(0.05)

        assert s_ok == 200 and body_ok["status"] == "completed"
        assert s_fail == 200 and body_fail["status"] == "failed"
        assert "simulated engine failure" in body_fail["error"]["message"]

        transitions = [
            r["to_state"]
            for r in api_conn.execute(
                "SELECT to_state FROM worker_job_transitions WHERE job_id='RUN-OK' ORDER BY id ASC"
            ).fetchall()
        ]
        assert transitions == ["accepted", "running", "succeeded"]
    finally:
        worker.stop()
        api_conn.close()
