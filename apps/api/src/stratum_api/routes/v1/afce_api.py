"""H-009 Stage A: POST /api/v1/analysis/afce submission and status fallback.

Reuses the existing ``worker_jobs`` / ``worker_job_transitions`` tables from
``002_worker_jobs_and_results.sql`` without introducing any new job table.
Internal DB state names remain ``accepted | running | succeeded | failed`` and
map externally to ``queued | running | completed | failed``.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
from typing import Any, Mapping
import uuid

from stratum_api.middleware.auth import AuthenticationError, AuthProvider

_STATE_MAP = {
    "accepted": (202, "queued"),
    "running": (202, "running"),
    "succeeded": (200, "completed"),
    "failed": (200, "failed"),
}


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _req_id() -> str:
    return f"req-{uuid.uuid4().hex[:12]}"


def _error(status: int, code: str, message: str) -> tuple[int, dict[str, Any]]:
    return status, {
        "schema_version": "1.0.0",
        "code": code,
        "message": message,
        "request_id": _req_id(),
    }


def _validate_afce_request(body: Any) -> dict[str, Any]:
    if not isinstance(body, Mapping):
        raise ValueError("Request body must be a JSON object")
    if body.get("schema_version") != "1.0.0":
        raise ValueError("schema_version must be '1.0.0'")
    for key in ("run_id", "snapshot_id", "ring_id"):
        val = body.get(key)
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"'{key}' must be a non-empty string")
    seeds = body.get("seed_transaction_ids")
    if not isinstance(seeds, list) or not seeds or not all(isinstance(s, str) and s for s in seeds):
        raise ValueError("'seed_transaction_ids' must be a non-empty list of strings")
    max_states = body.get("max_states")
    if not isinstance(max_states, int) or isinstance(max_states, bool) or max_states < 1:
        raise ValueError("'max_states' must be an integer >= 1")
    normalized = {
        "schema_version": "1.0.0",
        "run_id": body["run_id"],
        "snapshot_id": body["snapshot_id"],
        "ring_id": body["ring_id"],
        "seed_transaction_ids": list(seeds),
        "max_states": max_states,
    }
    for opt in ("dataset_id", "dataset_version"):
        if opt in body:
            if not isinstance(body[opt], str) or not body[opt].strip():
                raise ValueError(f"'{opt}' must be a non-empty string when supplied")
            normalized[opt] = body[opt]
    return normalized


class AFCEJobsAPIRouter:
    """Handles ``POST /api/v1/analysis/afce`` and job-status fallback for ``GET``."""

    def __init__(self, conn: sqlite3.Connection, auth: AuthProvider) -> None:
        self._conn = conn
        self._auth = auth

    def submit(
        self, *, body: Any, headers: Mapping[str, str]
    ) -> tuple[int, dict[str, Any]]:
        try:
            self._auth.authenticate(headers)
        except AuthenticationError as exc:
            return _error(401, "unauthorized", str(exc))

        try:
            req = _validate_afce_request(body)
        except ValueError as exc:
            return _error(400, "invalid_request", str(exc))

        run_id = req["run_id"]
        canonical = json.dumps(req, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest().upper()
        now = _utc_now()

        with self._conn:
            existing = self._conn.execute(
                "SELECT payload_sha256, state FROM worker_jobs WHERE job_id = ?",
                (run_id,),
            ).fetchone()
            if existing is not None:
                if existing["payload_sha256"] != digest:
                    return _error(
                        409,
                        "conflict",
                        f"run_id '{run_id}' already exists with a different payload",
                    )
                _, ext_status = _STATE_MAP[existing["state"]]
                return 202, {
                    "schema_version": "1.0.0",
                    "run_id": run_id,
                    "status": ext_status,
                    "request_id": _req_id(),
                }

            worker_request_json = json.dumps(
                {
                    "schema_version": "1.0.0",
                    "job_id": run_id,
                    "dataset_id": req.get("dataset_id", ""),
                    "dataset_version": req.get("dataset_version", "v1"),
                    "snapshot_id": req["snapshot_id"],
                    "configuration": {"run_id": run_id, "afce_request": req},
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            self._conn.execute(
                """
                INSERT INTO worker_jobs
                    (job_id, request_json, payload_sha256, state, result_ref, error_message,
                     attempt_count, created_at, updated_at)
                VALUES (?, ?, ?, 'accepted', NULL, NULL, 0, ?, ?)
                """,
                (run_id, worker_request_json, digest, now, now),
            )
            self._conn.execute(
                """
                INSERT INTO worker_job_transitions
                    (job_id, from_state, to_state, error_message, transitioned_at)
                VALUES (?, NULL, 'accepted', NULL, ?)
                """,
                (run_id, now),
            )

        return 202, {
            "schema_version": "1.0.0",
            "run_id": run_id,
            "status": "queued",
            "request_id": _req_id(),
        }

    def get_status(self, run_id: str) -> tuple[int, dict[str, Any]] | None:
        row = self._conn.execute(
            "SELECT state, error_message FROM worker_jobs WHERE job_id = ?",
            (run_id,),
        ).fetchone()
        if row is None:
            return None
        http_status, ext_status = _STATE_MAP[row["state"]]
        payload: dict[str, Any] = {
            "schema_version": "1.0.0",
            "run_id": run_id,
            "status": ext_status,
        }
        if ext_status == "failed":
            payload["error"] = {
                "schema_version": "1.0.0",
                "code": "analysis_failed",
                "message": row["error_message"] or "The analysis run failed.",
                "request_id": _req_id(),
            }
        return http_status, payload
