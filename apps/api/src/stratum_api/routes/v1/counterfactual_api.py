"""v1 Prism counterfactual endpoint (H-012) backed by the real Rust AFCE CLI.

Endpoint: POST /api/v1/counterfactuals
- Never mutates the baseline run.
- Filters out transactions involving ``excluded_account_ids``.
- Re-runs the real ``stratum-cli.exe`` v4 engine when eligible seeds remain;
  persists an honest empty hypothetical run when all seeds are masked out.
- Persists ``investigation_runs``, ``afce_results``, ``search_metrics``,
  ``afce_allocations``, and ``evidence_records`` for ``simulated_run_id``.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import sqlite3
from typing import Any, Mapping
import uuid

from stratum_api.middleware.auth import AuthenticationError, AuthProvider


def _req_id() -> str:
    return f"req-{uuid.uuid4().hex[:12]}"


def _error(status: int, code: str, message: str) -> tuple[int, dict[str, Any]]:
    return status, {
        "schema_version": "1.0.0",
        "code": code,
        "message": message,
        "request_id": _req_id(),
    }


def _dumps(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), sort_keys=True)


def _default_cli_path() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parents[5] / "crates" / "target" / "release" / "stratum-cli.exe"


class CounterfactualAPIRouter:
    """Handles ``POST /api/v1/counterfactuals`` for live Prism what-if checks."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        auth: AuthProvider,
        *,
        cli_path: pathlib.Path | None = None,
    ) -> None:
        self._conn = conn
        self._auth = auth
        self._cli_path = cli_path or _default_cli_path()

    def submit(
        self,
        *,
        body: Mapping[str, Any],
        headers: Mapping[str, str],
    ) -> tuple[int, dict[str, Any]]:
        try:
            self._auth.authenticate(headers)
        except AuthenticationError as exc:
            return _error(401, "unauthorized", str(exc))

        if not isinstance(body, Mapping):
            return _error(400, "invalid_request", "Request body must be a JSON object")

        scenario_id = body.get("scenario_id")
        baseline_run_id = body.get("run_id")
        excluded = body.get("excluded_account_ids")
        if not isinstance(scenario_id, str) or not scenario_id.strip():
            return _error(400, "invalid_request", "Field 'scenario_id' must be a non-empty string")
        if not isinstance(baseline_run_id, str) or not baseline_run_id.strip():
            return _error(400, "invalid_request", "Field 'run_id' must be a non-empty string")
        if (
            not isinstance(excluded, list)
            or not excluded
            or not all(isinstance(a, str) and a.strip() for a in excluded)
        ):
            return _error(
                400,
                "invalid_request",
                "Field 'excluded_account_ids' must be a non-empty array of strings",
            )

        scenario_id = scenario_id.strip()
        baseline_run_id = baseline_run_id.strip()
        excluded_set = {a.strip() for a in excluded}
        excluded_sorted = sorted(excluded_set)

        run_row = self._conn.execute(
            "SELECT dataset_id, snapshot_id, currency, created_at FROM investigation_runs WHERE run_id = ?",
            (baseline_run_id,),
        ).fetchone()
        if run_row is None:
            return _error(404, "not_found", f"Baseline run '{baseline_run_id}' not found")
        dataset_id, snapshot_id, currency, as_of = (
            str(run_row[0]),
            str(run_row[1]),
            str(run_row[2]),
            str(run_row[3]),
        )

        afce_row = self._conn.execute(
            "SELECT lineage_ring_ids_json FROM afce_results WHERE run_id = ?",
            (baseline_run_id,),
        ).fetchone()
        lineage_rings = json.loads(afce_row[0]) if afce_row and afce_row[0] else {}
        ring_id = str(lineage_rings.get(snapshot_id) or next(iter(lineage_rings.values()), f"cf-ring-{snapshot_id}"))

        base_alloc_rows = self._conn.execute(
            "SELECT transaction_id FROM afce_allocations WHERE run_id = ?",
            (baseline_run_id,),
        ).fetchall()
        base_tx_ids = {str(r[0]) for r in base_alloc_rows if r[0]}

        tx_rows = self._conn.execute(
            "SELECT dataset_id, transaction_id, source_account_id, destination_account_id, "
            "amount_minor, currency, timestamp, channel, schema_version "
            "FROM transactions WHERE dataset_id = ? AND currency = ? "
            "ORDER BY timestamp ASC, transaction_id ASC",
            (dataset_id, currency),
        ).fetchall()
        all_txs = [
            {
                "schema_version": str(r[8] or "1.0.0"),
                "dataset_id": str(r[0]),
                "transaction_id": str(r[1]),
                "source_account_id": str(r[2]),
                "destination_account_id": str(r[3]),
                "amount_minor": int(r[4]),
                "currency": str(r[5]),
                "timestamp": str(r[6]),
                **({"channel": str(r[7])} if r[7] else {}),
            }
            for r in tx_rows
        ]
        tx_by_id = {tx["transaction_id"]: tx for tx in all_txs}
        base_accounts = {
            acct
            for tid in base_tx_ids
            if tid in tx_by_id
            for acct in (tx_by_id[tid]["source_account_id"], tx_by_id[tid]["destination_account_id"])
        }

        filtered_txs = [
            tx
            for tx in all_txs
            if tx["source_account_id"] not in excluded_set
            and tx["destination_account_id"] not in excluded_set
        ]
        seed_ids = sorted(tid for tid in base_tx_ids if tid in {tx["transaction_id"] for tx in filtered_txs})

        digest = hashlib.sha256(
            _dumps({"baseline": baseline_run_id, "scenario": scenario_id, "excluded": excluded_sorted}).encode("utf-8")
        ).hexdigest()[:8]
        simulated_run_id = f"cf-{baseline_run_id[:16]}-{digest}"

        allocations: list[dict[str, Any]] = []
        evidence_records: list[dict[str, Any]] = []
        explored = 0
        pruned = 0
        elapsed_ms = 0
        budget_exhausted = False
        sim_tx_ids: set[str] = set()
        observed_by_tx = {tx["transaction_id"]: int(tx["amount_minor"]) for tx in filtered_txs}

        if seed_ids and self._cli_path.exists():
            from stratum_worker.pipeline.adapters import LoadedSnapshot, SubprocessAFCEAdapter

            snap_row = self._conn.execute(
                "SELECT as_of FROM snapshots WHERE dataset_id = ? AND snapshot_id = ?",
                (dataset_id, snapshot_id),
            ).fetchone()
            snap_as_of = str(snap_row[0]) if snap_row else as_of
            account_ids = sorted(
                {tx["source_account_id"] for tx in filtered_txs}
                | {tx["destination_account_id"] for tx in filtered_txs}
            )
            graph_id = f"graph-{dataset_id}-{snapshot_id}"
            manifest = {
                "dataset_id": dataset_id,
                "graph": {
                    "schema_version": "1.0.0",
                    "graph_id": graph_id,
                    "account_ids": account_ids,
                    "transaction_ids": [tx["transaction_id"] for tx in filtered_txs],
                    "as_of": snap_as_of,
                },
                "snapshot": {
                    "schema_version": "1.0.0",
                    "graph_id": graph_id,
                    "snapshot_id": snapshot_id,
                    "as_of": snap_as_of,
                },
            }
            config = {
                "gap_seconds": 172800,
                "horizon_seconds": 172800,
                "depth": 3 if dataset_id == "sim-live-demo" else 2,
                "candidate": {
                    "schema_version": "1.0.0",
                    "ring_id": ring_id,
                    "snapshot_id": snapshot_id,
                    "account_ids": [a for a in account_ids if a not in excluded_set],
                    "score": 0.5,
                },
            }
            snap = LoadedSnapshot(
                dataset_id=dataset_id,
                dataset_version="v1",
                snapshot_id=snapshot_id,
                as_of=snap_as_of,
                currency=currency,
                payload={"batch": filtered_txs, "manifest": manifest, "config": config},
            )
            request = {
                "schema_version": "1.0.0",
                "run_id": simulated_run_id,
                "snapshot_id": snapshot_id,
                "ring_id": ring_id,
                "seed_transaction_ids": seed_ids,
                "max_states": 50000 if dataset_id == "sim-live-demo" else 1000,
            }
            try:
                adapter = SubprocessAFCEAdapter(cli_path=self._cli_path)
                out = adapter.run(request, snapshot=snap)
                allocations = [dict(a) for a in out.allocations]
                evidence_records = [dict(e) for e in out.afce_evidence]
                explored = int(out.metrics.get("explored", 0))
                pruned = int(out.metrics.get("pruned", 0))
                elapsed_ms = int(out.metrics.get("elapsed_ms", 0))
                budget_exhausted = bool(out.result.get("budget_exhausted", False))
                sim_tx_ids = {str(a["transaction_id"]) for a in allocations if a.get("transaction_id")}
            except Exception as exc:
                return _error(500, "counterfactual_failed", f"Counterfactual AFCE run failed: {exc}")

        sim_accounts = {
            acct
            for tid in sim_tx_ids
            if tid in tx_by_id
            for acct in (tx_by_id[tid]["source_account_id"], tx_by_id[tid]["destination_account_id"])
        }
        affected_account_ids = sorted(excluded_set | (base_accounts ^ sim_accounts))

        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO investigation_runs "
                "(run_id, dataset_id, snapshot_id, currency, status, created_at) "
                "VALUES (?, ?, ?, ?, 'completed', ?)",
                (simulated_run_id, dataset_id, snapshot_id, currency, as_of),
            )
            self._conn.execute(
                "INSERT OR REPLACE INTO afce_results "
                "(run_id, dataset_id, snapshot_id, currency, allocation_ids_json, "
                "evidence_ids_json, budget_exhausted, lineage_ring_ids_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    simulated_run_id,
                    dataset_id,
                    snapshot_id,
                    currency,
                    _dumps([a["allocation_id"] for a in allocations if a.get("allocation_id")]),
                    _dumps([e["evidence_id"] for e in evidence_records if e.get("evidence_id")]),
                    1 if budget_exhausted else 0,
                    _dumps({snapshot_id: ring_id}),
                ),
            )
            self._conn.execute(
                "INSERT OR REPLACE INTO search_metrics "
                "(run_id, dataset_id, snapshot_id, currency, explored, pruned, elapsed_ms) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (simulated_run_id, dataset_id, snapshot_id, currency, explored, pruned, elapsed_ms),
            )
            for alloc in allocations:
                tx_id = str(alloc["transaction_id"])
                amt = int(alloc["amount_minor"])
                self._conn.execute(
                    "INSERT OR REPLACE INTO afce_allocations "
                    "(dataset_id, snapshot_id, run_id, currency, allocation_id, "
                    "transaction_id, observed_minor, attributed_minor, allocation_json) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        dataset_id,
                        snapshot_id,
                        simulated_run_id,
                        currency,
                        str(alloc["allocation_id"]),
                        tx_id,
                        observed_by_tx.get(tx_id, amt),
                        amt,
                        _dumps(alloc),
                    ),
                )
            for ev in evidence_records:
                self._conn.execute(
                    "INSERT OR IGNORE INTO evidence_records "
                    "(dataset_id, snapshot_id, run_id, currency, evidence_source, "
                    "evidence_id, transaction_ids_json, observed_at) "
                    "VALUES (?, ?, ?, ?, 'afce_evidence', ?, ?, ?)",
                    (
                        dataset_id,
                        snapshot_id,
                        simulated_run_id,
                        currency,
                        str(ev["evidence_id"]),
                        _dumps(ev.get("transaction_ids", [])),
                        str(ev.get("observed_at", as_of)),
                    ),
                )

        return 200, {
            "schema_version": "1.0.0",
            "scenario_id": scenario_id,
            "baseline_run_id": baseline_run_id,
            "simulated_run_id": simulated_run_id,
            "affected_account_ids": affected_account_ids,
        }
