"""Integration tests for H-009 Stage B BackgroundJobWorker."""

from __future__ import annotations

import pathlib
import sqlite3
import time

from stratum_worker.jobs.background import BackgroundJobWorker
from stratum_worker.jobs.runner import InvestigationRunner, RunnerExecutionError
from stratum_worker.models import InvestigationResult, JobState, WorkerJobRequest
from stratum_worker.storage import SQLiteJobStore

_MIGRATION_002 = (
    pathlib.Path(__file__).resolve().parents[2]
    / "api"
    / "migrations"
    / "002_worker_jobs_and_results.sql"
)


def _open(db: pathlib.Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(_MIGRATION_002.read_text(encoding="utf-8"))
    return conn


class _StubRunner(InvestigationRunner):
    def __init__(self, fail_ids: set[str] | None = None) -> None:
        self.fail_ids = fail_ids or set()
        self.executed: list[str] = []

    def run(self, request: WorkerJobRequest) -> InvestigationResult:
        self.executed.append(request.job_id)
        if request.job_id in self.fail_ids:
            raise RunnerExecutionError("boom")
        return InvestigationResult(
            job_id=request.job_id,
            run_id=request.job_id,
            dataset_id=request.dataset_id,
            dataset_version=request.dataset_version,
            snapshot_id=request.snapshot_id,
            artifact_refs=(f"sqlite://runs/{request.job_id}",),
        )


def test_background_worker_executes_recovers_and_stops(tmp_path: pathlib.Path) -> None:
    db = tmp_path / "bg.db"
    conn = _open(db)
    jobs = SQLiteJobStore(conn)
    for jid in ("job-ok", "job-fail", "job-interrupted"):
        jobs.accept_or_get(
            WorkerJobRequest(
                schema_version="1.0.0",
                job_id=jid,
                dataset_id="ds-1",
                dataset_version="v1",
                snapshot_id="snap-1",
            )
        )
    # Simulate an interrupted running job left behind before restart
    with conn:
        conn.execute("UPDATE worker_jobs SET state='running' WHERE job_id='job-interrupted'")
    conn.close()

    runner = _StubRunner(fail_ids={"job-fail"})
    worker = BackgroundJobWorker(
        db_path=db,
        runner_factory=lambda _c: runner,
        poll_interval_seconds=0.05,
    )
    worker.start()
    worker.start()  # idempotent start guard

    deadline = time.monotonic() + 5.0
    check = _open(db)
    try:
        while time.monotonic() < deadline:
            states = {
                r["job_id"]: r["state"]
                for r in check.execute("SELECT job_id, state FROM worker_jobs").fetchall()
            }
            if all(s in ("succeeded", "failed") for s in states.values()):
                break
            time.sleep(0.05)

        assert states["job-ok"] == JobState.SUCCEEDED.value
        assert states["job-interrupted"] == JobState.SUCCEEDED.value
        assert states["job-fail"] == JobState.FAILED.value
        assert "job-interrupted" in worker.recovered_job_ids
        assert sorted(runner.executed) == ["job-fail", "job-interrupted", "job-ok"]
    finally:
        worker.stop()
        check.close()

    assert not worker.is_running
