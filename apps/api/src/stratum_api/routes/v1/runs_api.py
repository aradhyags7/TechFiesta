"""Phase 4.2: Authenticated POST /api/v1/runs and GET /api/v1/runs/{run_id} APIs."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
from typing import Any, Mapping
import uuid

from stratum_api.middleware.auth import AuthenticationError, AuthProvider

_STATE_MAP: dict[str, str] = {
    "accepted": "queued",
    "running": "running",
    "succeeded": "completed",
    "failed": "failed",
}

_DEFAULT_SIM_SCENARIO = "multi-layer-chain"
_DEFAULT_SIM_SEED = 42
_DEFAULT_SIM_ACCOUNT_COUNT = 12
_DEFAULT_SIM_EVENT_COUNT = 20
_DEFAULT_SIM_START_TIME = "2026-01-21T00:00:00Z"

# Confirmed H-013 minimum event counts per scenario.
# 'normal' keeps the current safe >= 1 check pending confirmation of 0-event handling.
_SCENARIO_MIN_EVENTS: dict[str, int] = {
    "normal": 1,
    "fan-in": 3,
    "fan-out": 3,
    "circular-network": 3,
    "merchant-exposure": 3,
    "multi-layer-chain": 4,
    "gather-scatter": 5,
    "connected-networks": 5,
    "scatter-gather": 6,
    "gradual-emergence": 9,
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


def _header(headers: Mapping[str, str], name: str) -> str | None:
    target = name.lower()
    for k, v in headers.items():
        if k.lower() == target and isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _parse_utc(ts: str) -> dt.datetime:
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _validate_chronos_history(
    conn: sqlite3.Connection,
    dataset_id: str,
    raw: Any,
) -> tuple[dict[str, Any] | None, tuple[int, dict[str, Any]] | None]:
    if not isinstance(raw, dict):
        return None, _error(400, "invalid_request", "Field 'chronos_history' must be a JSON object")
    if set(raw.keys()) != {"anchor", "snapshots"}:
        return None, _error(
            400,
            "invalid_request",
            "Field 'chronos_history' must contain exactly 'anchor' and 'snapshots' (references only)",
        )
    anchor = raw["anchor"]
    if not isinstance(anchor, dict) or set(anchor.keys()) != {"snapshot_id", "ring_id"}:
        return None, _error(400, "invalid_request", "chronos_history.anchor must contain exactly 'snapshot_id' and 'ring_id'")
    anchor_snap = anchor["snapshot_id"]
    anchor_ring = anchor["ring_id"]
    if not isinstance(anchor_snap, str) or not anchor_snap.strip() or not isinstance(anchor_ring, str) or not anchor_ring.strip():
        return None, _error(400, "invalid_request", "chronos_history.anchor IDs must be non-empty strings")
    anchor_snap, anchor_ring = anchor_snap.strip(), anchor_ring.strip()

    snaps = raw["snapshots"]
    if not isinstance(snaps, list) or len(snaps) < 6 or len(snaps) > 90:
        return None, _error(400, "invalid_request", "chronos_history.snapshots must contain between 6 and 90 references")

    seen: set[str] = set()
    normalized_snaps: list[dict[str, Any]] = []
    as_of_times: list[dt.datetime] = []
    for entry in snaps:
        if not isinstance(entry, dict) or not set(entry.keys()).issubset({"snapshot_id", "source_run_id"}):
            return None, _error(
                400,
                "invalid_request",
                "Each chronos_history.snapshots entry may contain only 'snapshot_id' and optional 'source_run_id'",
            )
        sid = entry.get("snapshot_id")
        if not isinstance(sid, str) or not sid.strip():
            return None, _error(400, "invalid_request", "Each chronos_history snapshot_id must be a non-empty string")
        sid = sid.strip()
        if sid in seen:
            return None, _error(400, "invalid_request", f"Duplicate snapshot_id '{sid}' in chronos_history")
        seen.add(sid)

        snap_row = conn.execute(
            "SELECT as_of FROM snapshots WHERE dataset_id = ? AND snapshot_id = ? LIMIT 1",
            (dataset_id, sid),
        ).fetchone()
        if snap_row is None:
            return None, _error(400, "invalid_request", f"Snapshot '{sid}' not found in dataset '{dataset_id}'")
        try:
            as_of_dt = _parse_utc(str(snap_row[0]))
        except ValueError:
            return None, _error(400, "invalid_request", f"Snapshot '{sid}' has an invalid stored as_of timestamp")
        if as_of_times and (as_of_dt - as_of_times[-1]).total_seconds() != 86400:
            return None, _error(
                400,
                "invalid_request",
                "chronos_history.snapshots must be strictly oldest-first with exactly 1 day between consecutive snapshots",
            )
        as_of_times.append(as_of_dt)

        norm_entry: dict[str, Any] = {"snapshot_id": sid}
        src_run = entry.get("source_run_id")
        if src_run is not None:
            if not isinstance(src_run, str) or not src_run.strip():
                return None, _error(400, "invalid_request", "source_run_id must be a non-empty string when provided")
            src_run = src_run.strip()
            run_row = conn.execute(
                "SELECT 1 FROM investigation_runs WHERE run_id = ? AND dataset_id = ? AND snapshot_id = ? LIMIT 1",
                (src_run, dataset_id, sid),
            ).fetchone()
            if run_row is None:
                return None, _error(
                    400,
                    "invalid_request",
                    f"source_run_id '{src_run}' does not belong to dataset '{dataset_id}' and snapshot '{sid}'",
                )
            norm_entry["source_run_id"] = src_run
        normalized_snaps.append(norm_entry)

    ring_row = conn.execute(
        "SELECT 1 FROM candidate_rings WHERE dataset_id = ? AND snapshot_id = ? AND ring_id = ? LIMIT 1",
        (dataset_id, anchor_snap, anchor_ring),
    ).fetchone()
    if ring_row is None:
        return None, _error(
            400,
            "invalid_request",
            f"Anchor ring '{anchor_ring}' not found in dataset '{dataset_id}' and snapshot '{anchor_snap}'",
        )

    return {"anchor": {"snapshot_id": anchor_snap, "ring_id": anchor_ring}, "snapshots": normalized_snaps}, None


def _safe_error_message(raw: str | None) -> str:
    """Return a single-line human-readable error message without tracebacks or paths."""
    if not raw or not raw.strip():
        return "The investigation run failed."
    text = raw.strip().splitlines()[0].strip()
    if not text or "Traceback" in text or "File \"" in text:
        return "The investigation run failed."
    return text[:300]


class RunsAPIRouter:
    """Handles ``POST /api/v1/runs`` and ``GET /api/v1/runs/{run_id}``."""

    def __init__(self, conn: sqlite3.Connection, auth: AuthProvider) -> None:
        self._conn = conn
        self._auth = auth

    def create_run(
        self, *, body: Any, headers: Mapping[str, str]
    ) -> tuple[int, dict[str, Any]]:
        try:
            self._auth.authenticate(headers)
        except AuthenticationError as exc:
            return _error(401, "unauthorized", str(exc))

        if not isinstance(body, dict):
            return _error(400, "invalid_request", "Request body must be a JSON object")

        dataset_id = body.get("dataset_id")
        if not isinstance(dataset_id, str) or not dataset_id.strip():
            return _error(400, "invalid_request", "Field 'dataset_id' must be a non-empty string")
        dataset_id = dataset_id.strip()

        currency = body.get("currency", "USD")
        if not isinstance(currency, str) or len(currency) != 3 or not currency.isupper():
            return _error(400, "invalid_request", "Field 'currency' must be a 3-letter uppercase ISO-4217 code")

        seed = body.get("seed")
        if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int) or seed < 0):
            return _error(400, "invalid_request", "Field 'seed' must be a non-negative integer when provided")

        scenario_id = body.get("scenario_id")
        if scenario_id is not None:
            if not isinstance(scenario_id, str) or not scenario_id.strip():
                return _error(400, "invalid_request", "Field 'scenario_id' must be a non-empty string when provided")
            scenario_id = scenario_id.strip()
            if scenario_id not in _SCENARIO_MIN_EVENTS:
                return _error(
                    400,
                    "invalid_request",
                    f"Unsupported scenario_id '{scenario_id}'. Supported: {sorted(_SCENARIO_MIN_EVENTS)}",
                )

        event_count = body.get("event_count")
        if event_count is not None:
            if isinstance(event_count, bool) or not isinstance(event_count, int) or event_count < 1:
                return _error(400, "invalid_request", "Field 'event_count' must be a positive integer when provided")
            if scenario_id is not None:
                min_events = _SCENARIO_MIN_EVENTS[scenario_id]
                if event_count < min_events:
                    return _error(
                        400,
                        "invalid_request",
                        f"Scenario '{scenario_id}' requires event_count >= {min_events}",
                    )

        account_count = body.get("account_count")
        if account_count is not None and (isinstance(account_count, bool) or not isinstance(account_count, int) or account_count < 1):
            return _error(400, "invalid_request", "Field 'account_count' must be a positive integer when provided")

        start_time = body.get("start_time")
        if start_time is not None and (not isinstance(start_time, str) or not start_time.strip() or not start_time.strip().endswith("Z")):
            return _error(400, "invalid_request", "Field 'start_time' must be an ISO-8601 UTC timestamp ending in 'Z'")
        start_time = start_time.strip() if isinstance(start_time, str) else None

        effective_scenario_id = scenario_id if scenario_id is not None else _DEFAULT_SIM_SCENARIO
        effective_seed = seed if seed is not None else _DEFAULT_SIM_SEED
        effective_event_count = event_count if event_count is not None else _DEFAULT_SIM_EVENT_COUNT
        effective_account_count = account_count if account_count is not None else _DEFAULT_SIM_ACCOUNT_COUNT
        effective_start_time = start_time if start_time is not None else _DEFAULT_SIM_START_TIME

        chronos_history: dict[str, Any] | None = None
        if "chronos_history" in body and body["chronos_history"] is not None:
            chronos_history, ch_err = _validate_chronos_history(self._conn, dataset_id, body["chronos_history"])
            if ch_err is not None:
                return ch_err

        window = body.get("window")
        if window is not None and not isinstance(window, dict):
            return _error(400, "invalid_request", "Field 'window' must be a JSON object when provided")

        idem_key = body.get("idempotency_key") or _header(headers, "Idempotency-Key")
        if idem_key is not None and (not isinstance(idem_key, str) or not idem_key.strip()):
            return _error(400, "invalid_request", "Field 'idempotency_key' must be a non-empty string")
        idem_key = idem_key.strip() if isinstance(idem_key, str) else None

        normalized = {
            "dataset_id": dataset_id,
            "currency": currency,
            "scenario_id": effective_scenario_id,
            "seed": effective_seed,
            "event_count": effective_event_count,
            "account_count": effective_account_count,
            "start_time": effective_start_time,
            "window": window,
        }
        if chronos_history is not None:
            normalized["chronos_history"] = chronos_history
        canonical = json.dumps(normalized, sort_keys=True, separators=(",", ":"))
        payload_digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest().upper()

        if idem_key is not None:
            job_id = "run-" + hashlib.sha256(f"idem:{idem_key}".encode("utf-8")).hexdigest()[:16]
        else:
            job_id = f"run-{uuid.uuid4().hex[:16]}"
        snapshot_id = f"snap-{job_id[4:]}"
        case_id = f"CASE-{job_id}"
        now = _utc_now()

        with self._conn:
            existing = self._conn.execute(
                "SELECT payload_sha256, state FROM worker_jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
            if existing is not None:
                if existing[0] != payload_digest:
                    return _error(
                        409,
                        "conflict",
                        f"idempotency_key '{idem_key}' already used with a different payload",
                    )
                return 202, {
                    "schema_version": "1.0.0",
                    "run_id": job_id,
                    "dataset_id": dataset_id,
                    "snapshot_id": snapshot_id,
                    "case_id": case_id,
                    "currency": currency,
                    "status": _STATE_MAP.get(existing[1], str(existing[1])),
                    "request_id": _req_id(),
                }

            self._conn.execute(
                "INSERT OR IGNORE INTO datasets (dataset_id, created_at) VALUES (?, ?)",
                (dataset_id, now),
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO snapshots (dataset_id, snapshot_id, as_of, currency) VALUES (?, ?, ?, ?)",
                (dataset_id, snapshot_id, now, currency),
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO investigation_runs "
                "(run_id, dataset_id, snapshot_id, currency, status, created_at) "
                "VALUES (?, ?, ?, ?, 'queued', ?)",
                (job_id, dataset_id, snapshot_id, currency, now),
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO cases "
                "(case_id, dataset_id, status, current_run_id, ring_ids_json, evidence_ids_json, created_at) "
                "VALUES (?, ?, 'open', ?, '[]', '[]', ?)",
                (case_id, dataset_id, job_id, now),
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO case_runs (case_id, run_id, is_current, linked_at) VALUES (?, ?, 1, ?)",
                (case_id, job_id, now),
            )
            self._conn.execute(
                "INSERT INTO worker_jobs "
                "(job_id, request_json, payload_sha256, state, created_at, updated_at) "
                "VALUES (?, ?, ?, 'accepted', ?, ?)",
                (
                    job_id,
                    json.dumps(
                        {
                            "schema_version": "1.0.0",
                            "job_id": job_id,
                            "dataset_id": dataset_id,
                            "dataset_version": "v1",
                            "snapshot_id": snapshot_id,
                            "configuration": {
                                "run_id": job_id,
                                "case_id": case_id,
                                "currency": currency,
                                "scenario_id": effective_scenario_id,
                                "seed": effective_seed,
                                "event_count": effective_event_count,
                                "account_count": effective_account_count,
                                "start_time": effective_start_time,
                                "window": window,
                                **({"chronos_history": chronos_history} if chronos_history is not None else {}),
                            },
                        },
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                    payload_digest,
                    now,
                    now,
                ),
            )

        return 202, {
            "schema_version": "1.0.0",
            "run_id": job_id,
            "dataset_id": dataset_id,
            "snapshot_id": snapshot_id,
            "case_id": case_id,
            "currency": currency,
            "status": "queued",
            "request_id": _req_id(),
        }

    def get_run(self, *, run_id: str) -> tuple[int, dict[str, Any]]:
        run_row = self._conn.execute(
            "SELECT run_id, dataset_id, snapshot_id, currency, status, created_at "
            "FROM investigation_runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        if run_row is None:
            return _error(404, "not_found", f"Run '{run_id}' not found")

        job_row = self._conn.execute(
            "SELECT state, error_message, request_json FROM worker_jobs WHERE job_id = ?", (run_id,)
        ).fetchone()
        status = _STATE_MAP.get(job_row[0], str(run_row[4])) if job_row else str(run_row[4])
        error_msg = job_row[1] if job_row and len(job_row) > 1 else None
        raw_req = job_row[2] if job_row and len(job_row) > 2 else None

        case_row = self._conn.execute(
            "SELECT case_id FROM case_runs WHERE run_id = ? LIMIT 1", (run_id,)
        ).fetchone()
        payload: dict[str, Any] = {
            "schema_version": "1.0.0",
            "run_id": run_row[0],
            "dataset_id": run_row[1],
            "snapshot_id": run_row[2],
            "case_id": case_row[0] if case_row else None,
            "currency": run_row[3],
            "status": status,
            "created_at": run_row[5],
        }
        if status == "failed":
            payload["error"] = {
                "schema_version": "1.0.0",
                "code": "run_failed",
                "message": _safe_error_message(error_msg),
                "request_id": _req_id(),
            }
        elif status == "completed" and raw_req:
            result_row = self._conn.execute(
                "SELECT result_json FROM worker_results WHERE job_id = ? LIMIT 1",
                (run_id,),
            ).fetchone()
            if result_row and result_row[0]:
                try:
                    req_obj = json.loads(raw_req)
                    res_obj = json.loads(result_row[0])
                except (TypeError, json.JSONDecodeError):
                    req_obj, res_obj = {}, {}
                cfg = req_obj.get("configuration") if isinstance(req_obj, dict) else None
                meta = res_obj.get("execution_metadata") if isinstance(res_obj, dict) else None
                persisted_count = meta.get("persisted_transaction_count") if isinstance(meta, dict) else None
                if (
                    isinstance(cfg, dict)
                    and isinstance(cfg.get("scenario_id"), str)
                    and not isinstance(persisted_count, bool)
                    and isinstance(persisted_count, int)
                    and persisted_count >= 0
                ):
                    payload["result"] = {
                        "schema_version": "1.0.0",
                        "scenario_id": cfg["scenario_id"],
                        "dataset_id": str(run_row[1]),
                        "event_count": persisted_count,
                        "synthetic": True,
                    }
                    run_config: dict[str, Any] = {
                        "currency": str(run_row[3]),
                    }
                    if not isinstance(cfg.get("seed"), bool) and isinstance(cfg.get("seed"), int):
                        run_config["seed"] = cfg["seed"]
                    if not isinstance(cfg.get("event_count"), bool) and isinstance(cfg.get("event_count"), int):
                        run_config["requested_event_count"] = cfg["event_count"]
                    if not isinstance(cfg.get("account_count"), bool) and isinstance(cfg.get("account_count"), int):
                        run_config["account_count"] = cfg["account_count"]
                    if isinstance(cfg.get("start_time"), str):
                        run_config["start_time"] = cfg["start_time"]
                    payload["configuration"] = run_config
        return 200, payload
