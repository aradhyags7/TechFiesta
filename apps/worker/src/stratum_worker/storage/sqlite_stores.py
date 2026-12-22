"""SQLite-backed durable JobStore and ResultStore for STRATUM worker."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from typing import Any

from stratum_worker.models import (
    InvestigationResult,
    JobAcceptanceResult,
    JobRecord,
    JobState,
    PersistedResultRecord,
    WorkerJobRequest,
)

from .job_store import JobConflictError, JobNotFoundError, JobStore
from .result_store import ResultConflictError, ResultStore, ResultStoreError


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _request_from_json(raw: str) -> WorkerJobRequest:
    data = json.loads(raw)
    return WorkerJobRequest(
        schema_version=data["schema_version"],
        job_id=data["job_id"],
        dataset_id=data["dataset_id"],
        dataset_version=data["dataset_version"],
        snapshot_id=data["snapshot_id"],
        configuration=data.get("configuration", {}),
    )


def _result_to_dict(result: InvestigationResult) -> dict[str, Any]:
    return {
        "job_id": result.job_id,
        "run_id": result.run_id,
        "dataset_id": result.dataset_id,
        "dataset_version": result.dataset_version,
        "snapshot_id": result.snapshot_id,
        "artifact_refs": list(result.artifact_refs),
        "case_id": result.case_id,
        "execution_metadata": result.execution_metadata,
    }


def _result_from_dict(data: dict[str, Any]) -> InvestigationResult:
    return InvestigationResult(
        job_id=data["job_id"],
        run_id=data["run_id"],
        dataset_id=data["dataset_id"],
        dataset_version=data["dataset_version"],
        snapshot_id=data["snapshot_id"],
        artifact_refs=tuple(data.get("artifact_refs", ())),
        case_id=data.get("case_id"),
        execution_metadata=dict(data.get("execution_metadata", {})),
    )


class SQLiteJobStore(JobStore):
    """Durable SQLite JobStore supporting restarts, transitions, and crash recovery."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def _row_to_record(self, row: sqlite3.Row) -> JobRecord:
        return JobRecord(
            job_id=row["job_id"],
            request=_request_from_json(row["request_json"]),
            payload_sha256=row["payload_sha256"],
            state=JobState(row["state"]),
            result_ref=row["result_ref"],
            error_message=row["error_message"],
        )

    def accept_or_get(self, request: WorkerJobRequest) -> JobAcceptanceResult:
        digest = request.payload_digest()
        raw_request = json.dumps(request.to_dict(), sort_keys=True, separators=(",", ":"))
        now = _utc_now()
        with self._conn:
            existing = self._conn.execute(
                "SELECT * FROM worker_jobs WHERE job_id = ?", (request.job_id,)
            ).fetchone()
            if existing is not None:
                if existing["payload_sha256"] != digest:
                    raise JobConflictError(
                        f"job_id '{request.job_id}' already exists with a different payload"
                    )
                return JobAcceptanceResult(
                    record=self._row_to_record(existing), deduplicated=True
                )

            self._conn.execute(
                """
                INSERT INTO worker_jobs
                    (job_id, request_json, payload_sha256, state, result_ref, error_message,
                     attempt_count, created_at, updated_at)
                VALUES (?, ?, ?, ?, NULL, NULL, 0, ?, ?)
                """,
                (request.job_id, raw_request, digest, JobState.ACCEPTED.value, now, now),
            )
            self._conn.execute(
                """
                INSERT INTO worker_job_transitions
                    (job_id, from_state, to_state, error_message, transitioned_at)
                VALUES (?, NULL, ?, NULL, ?)
                """,
                (request.job_id, JobState.ACCEPTED.value, now),
            )
            record = JobRecord(
                job_id=request.job_id,
                request=request,
                payload_sha256=digest,
                state=JobState.ACCEPTED,
            )
            return JobAcceptanceResult(record=record, deduplicated=False)

    def get(self, job_id: str) -> JobRecord:
        row = self._conn.execute(
            "SELECT * FROM worker_jobs WHERE job_id = ?", (job_id,)
        ).fetchone()
        if row is None:
            raise JobNotFoundError(f"job_id '{job_id}' not found")
        return self._row_to_record(row)

    def save(self, record: JobRecord) -> JobRecord:
        now = _utc_now()
        with self._conn:
            existing = self._conn.execute(
                "SELECT state, attempt_count FROM worker_jobs WHERE job_id = ?",
                (record.job_id,),
            ).fetchone()
            if existing is None:
                raise JobNotFoundError(f"job_id '{record.job_id}' not found")
            prev_state = existing["state"]
            attempts = int(existing["attempt_count"])
            if record.state is JobState.RUNNING and prev_state != JobState.RUNNING.value:
                attempts += 1

            self._conn.execute(
                """
                UPDATE worker_jobs
                SET state = ?, result_ref = ?, error_message = ?,
                    attempt_count = ?, updated_at = ?
                WHERE job_id = ?
                """,
                (
                    record.state.value,
                    record.result_ref,
                    record.error_message,
                    attempts,
                    now,
                    record.job_id,
                ),
            )
            if prev_state != record.state.value:
                self._conn.execute(
                    """
                    INSERT INTO worker_job_transitions
                        (job_id, from_state, to_state, error_message, transitioned_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (record.job_id, prev_state, record.state.value, record.error_message, now),
                )
        return record

    def recover_interrupted_jobs(self) -> list[str]:
        """Reset non-terminal ``running`` jobs left after a crash back to ``accepted``."""
        now = _utc_now()
        with self._conn:
            rows = self._conn.execute(
                "SELECT job_id FROM worker_jobs WHERE state = ? ORDER BY job_id ASC",
                (JobState.RUNNING.value,),
            ).fetchall()
            recovered: list[str] = []
            for row in rows:
                job_id = row["job_id"]
                self._conn.execute(
                    """
                    UPDATE worker_jobs
                    SET state = ?, error_message = ?, updated_at = ?
                    WHERE job_id = ? AND state = ?
                    """,
                    (
                        JobState.ACCEPTED.value,
                        "recovered from interrupted running state",
                        now,
                        job_id,
                        JobState.RUNNING.value,
                    ),
                )
                self._conn.execute(
                    """
                    INSERT INTO worker_job_transitions
                        (job_id, from_state, to_state, error_message, transitioned_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        job_id,
                        JobState.RUNNING.value,
                        JobState.ACCEPTED.value,
                        "recovered from interrupted running state",
                        now,
                    ),
                )
                recovered.append(job_id)
        return recovered

    def get_attempt_count(self, job_id: str) -> int:
        row = self._conn.execute(
            "SELECT attempt_count FROM worker_jobs WHERE job_id = ?", (job_id,)
        ).fetchone()
        if row is None:
            raise JobNotFoundError(f"job_id '{job_id}' not found")
        return int(row["attempt_count"])

    def list_transitions(self, job_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM worker_job_transitions WHERE job_id = ? ORDER BY id ASC",
            (job_id,),
        ).fetchall()
        return [dict(r) for r in rows]


class SQLiteResultStore(ResultStore):
    """Durable SQLite ResultStore with idempotent identical writes and conflict checks."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def write(self, result: InvestigationResult) -> PersistedResultRecord:
        result_ref = f"results/{result.job_id}/{result.run_id}"
        payload_json = json.dumps(_result_to_dict(result), sort_keys=True, separators=(",", ":"))
        now = _utc_now()
        with self._conn:
            existing_job = self._conn.execute(
                "SELECT * FROM worker_results WHERE job_id = ?", (result.job_id,)
            ).fetchone()
            if existing_job is not None:
                if existing_job["result_ref"] != result_ref:
                    raise ResultConflictError(
                        f"job_id '{result.job_id}' already has persisted result "
                        f"'{existing_job['result_ref']}'"
                    )
                if existing_job["result_json"] != payload_json:
                    raise ResultConflictError(
                        f"job_id '{result.job_id}' already has conflicting result content"
                    )
                return PersistedResultRecord(result_ref=result_ref, result=result)

            existing_ref = self._conn.execute(
                "SELECT job_id FROM worker_results WHERE result_ref = ?", (result_ref,)
            ).fetchone()
            if existing_ref is not None:
                raise ResultConflictError(
                    f"result_ref '{result_ref}' already exists for another job"
                )

            self._conn.execute(
                """
                INSERT INTO worker_results
                    (result_ref, job_id, run_id, dataset_id, dataset_version,
                     snapshot_id, result_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    result_ref,
                    result.job_id,
                    result.run_id,
                    result.dataset_id,
                    result.dataset_version,
                    result.snapshot_id,
                    payload_json,
                    now,
                ),
            )
            return PersistedResultRecord(result_ref=result_ref, result=result)

    def read(self, result_ref: str) -> InvestigationResult:
        row = self._conn.execute(
            "SELECT result_json FROM worker_results WHERE result_ref = ?", (result_ref,)
        ).fetchone()
        if row is None:
            raise ResultStoreError(f"result_ref '{result_ref}' not found")
        return _result_from_dict(json.loads(row["result_json"]))

    def get_by_job_id(self, job_id: str) -> PersistedResultRecord | None:
        row = self._conn.execute(
            "SELECT result_ref, result_json FROM worker_results WHERE job_id = ?", (job_id,)
        ).fetchone()
        if row is None:
            return None
        return PersistedResultRecord(
            result_ref=row["result_ref"],
            result=_result_from_dict(json.loads(row["result_json"])),
        )
