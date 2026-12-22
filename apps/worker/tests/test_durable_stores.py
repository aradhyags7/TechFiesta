"""Tests for durable SQLiteJobStore and SQLiteResultStore across restarts."""

from __future__ import annotations

import pathlib
import sqlite3

import pytest

from stratum_worker.jobs import transition_job
from stratum_worker.models import InvestigationResult, JobState, WorkerJobRequest
from stratum_worker.storage import (
    JobConflictError,
    ResultConflictError,
    SQLiteJobStore,
    SQLiteResultStore,
)

_MIGRATION_002 = (
    pathlib.Path(__file__).resolve().parents[2]
    / "api"
    / "migrations"
    / "002_worker_jobs_and_results.sql"
)


def _open_db(path: pathlib.Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(_MIGRATION_002.read_text(encoding="utf-8"))
    return conn


def _req(job_id: str = "job-1", snapshot_id: str = "snap-1") -> WorkerJobRequest:
    return WorkerJobRequest(
        schema_version="1.0.0",
        job_id=job_id,
        dataset_id="ds-1",
        dataset_version="v1",
        snapshot_id=snapshot_id,
    )


def test_job_persistence_idempotency_and_restart(tmp_path: pathlib.Path) -> None:
    db_path = tmp_path / "stratum.db"
    conn = _open_db(db_path)
    jobs = SQLiteJobStore(conn)

    first = jobs.accept_or_get(_req())
    assert first.deduplicated is False
    dup = jobs.accept_or_get(_req())
    assert dup.deduplicated is True
    assert dup.record.job_id == first.record.job_id

    with pytest.raises(JobConflictError):
        jobs.accept_or_get(_req(snapshot_id="snap-OTHER"))

    transition_job(jobs, "job-1", JobState.RUNNING)
    conn.close()

    # Simulate worker restart
    conn2 = _open_db(db_path)
    jobs2 = SQLiteJobStore(conn2)
    assert jobs2.get("job-1").state is JobState.RUNNING
    assert jobs2.get_attempt_count("job-1") == 1

    recovered = jobs2.recover_interrupted_jobs()
    assert recovered == ["job-1"]
    assert jobs2.get("job-1").state is JobState.ACCEPTED
    assert len(jobs2.list_transitions("job-1")) == 3
    conn2.close()


def test_result_persistence_idempotency_and_conflict(tmp_path: pathlib.Path) -> None:
    db_path = tmp_path / "stratum.db"
    conn = _open_db(db_path)
    jobs = SQLiteJobStore(conn)
    results = SQLiteResultStore(conn)
    jobs.accept_or_get(_req())

    res = InvestigationResult(
        job_id="job-1",
        run_id="run-1",
        dataset_id="ds-1",
        dataset_version="v1",
        snapshot_id="snap-1",
        artifact_refs=("db://runs/run-1",),
    )
    persisted = results.write(res)
    # Identical retry is idempotent
    assert results.write(res).result_ref == persisted.result_ref

    with pytest.raises(ResultConflictError):
        results.write(
            InvestigationResult(
                job_id="job-1",
                run_id="run-1",
                dataset_id="ds-1",
                dataset_version="v1",
                snapshot_id="snap-1",
                artifact_refs=("db://runs/DIFFERENT",),
            )
        )
    conn.close()

    # Restart and verify durable read-back
    conn2 = _open_db(db_path)
    results2 = SQLiteResultStore(conn2)
    assert results2.read(persisted.result_ref) == res
    conn2.close()
