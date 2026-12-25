"""Concrete LineagePersistenceAdapter backed by apps/api LineageRepository (SQLite).

Persists dataset/snapshot/run lineage, AFCE results, SearchMetrics, separated
evidence sources (``afce_evidence`` vs ``identifier_associations``), and Stage 1
Intelligence outputs (``account_roles`` and ``bystander_assessments``).
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from .adapters import AFCEOutput, IntelligenceOutput, LineagePersistenceAdapter, LoadedSnapshot
from .errors import PersistenceError


def _dumps(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), sort_keys=True)


class SQLiteLineagePersistenceAdapter(LineagePersistenceAdapter):
    """Durably writes pipeline outputs and lineage into the shared SQLite database."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def persist_run(
        self,
        *,
        snapshot: LoadedSnapshot,
        run_id: str,
        ml_output: Any,
        afce_output: AFCEOutput,
        intelligence_output: IntelligenceOutput,
    ) -> tuple[str, ...]:
        ds = snapshot.dataset_id
        snap = snapshot.snapshot_id
        cur = snapshot.currency
        as_of = snapshot.as_of

        try:
            with self._conn:
                self._conn.execute(
                    "INSERT OR IGNORE INTO datasets (dataset_id, created_at) VALUES (?, ?)",
                    (ds, as_of),
                )
                self._conn.execute(
                    "INSERT OR IGNORE INTO snapshots (dataset_id, snapshot_id, as_of, currency) VALUES (?, ?, ?, ?)",
                    (ds, snap, as_of, cur),
                )
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO investigation_runs
                        (run_id, dataset_id, snapshot_id, currency, status, created_at)
                    VALUES (?, ?, ?, ?, 'completed', ?)
                    """,
                    (run_id, ds, snap, cur, as_of),
                )

                res = afce_output.result
                self._conn.execute(
                    """
                    INSERT OR REPLACE INTO afce_results
                        (run_id, dataset_id, snapshot_id, currency,
                         allocation_ids_json, evidence_ids_json, budget_exhausted,
                         lineage_ring_ids_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        ds,
                        snap,
                        cur,
                        _dumps(res.get("allocation_ids", [])),
                        _dumps(res.get("evidence_ids", [])),
                        1 if res.get("budget_exhausted", False) else 0,
                        _dumps(afce_output.lineage_ring_ids),
                    ),
                )

                metrics = afce_output.metrics
                self._conn.execute(
                    """
                    INSERT OR REPLACE INTO search_metrics
                        (run_id, dataset_id, snapshot_id, currency, explored, pruned, elapsed_ms)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        ds,
                        snap,
                        cur,
                        int(metrics.get("explored", 0)),
                        int(metrics.get("pruned", 0)),
                        int(metrics.get("elapsed_ms", 0)),
                    ),
                )

                for alloc in getattr(afce_output, "allocations", ()):
                    if not isinstance(alloc, dict) or not alloc.get("allocation_id"):
                        continue
                    self._conn.execute(
                        """
                        INSERT OR REPLACE INTO afce_allocations
                            (dataset_id, snapshot_id, run_id, currency, allocation_id,
                             transaction_id, observed_minor, attributed_minor, allocation_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            ds,
                            snap,
                            run_id,
                            str(alloc.get("currency") or cur),
                            str(alloc["allocation_id"]),
                            alloc.get("transaction_id"),
                            alloc.get("observed_minor"),
                            alloc.get("attributed_minor"),
                            _dumps(alloc),
                        ),
                    )

                for source_name, rows in (
                    ("afce_evidence", afce_output.afce_evidence),
                    ("identifier_associations", afce_output.identifier_associations),
                ):
                    for ev in rows:
                        if not isinstance(ev, dict) or "evidence_id" not in ev:
                            continue
                        self._conn.execute(
                            """
                            INSERT OR IGNORE INTO evidence_records
                                (dataset_id, snapshot_id, run_id, currency, evidence_source,
                                 evidence_id, transaction_ids_json, observed_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                ds,
                                snap,
                                run_id,
                                cur,
                                source_name,
                                ev["evidence_id"],
                                _dumps(ev.get("transaction_ids", [])),
                                ev.get("observed_at", as_of),
                            ),
                        )

                for role in intelligence_output.roles:
                    self._conn.execute(
                        """
                        INSERT OR REPLACE INTO account_roles
                            (dataset_id, snapshot_id, run_id, currency, ring_id,
                             account_id, role, confidence)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            ds,
                            role.get("snapshot_id", snap),
                            run_id,
                            cur,
                            role["ring_id"],
                            role["account_id"],
                            role["role"],
                            float(role["confidence"]),
                        ),
                    )

                for assessment in intelligence_output.bystander_assessments:
                    self._conn.execute(
                        """
                        INSERT OR REPLACE INTO bystander_assessments
                            (dataset_id, snapshot_id, run_id, currency, account_id,
                             evidence_ids_json, exposure_minor, review_required)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                        """,
                        (
                            ds,
                            snap,
                            run_id,
                            assessment.get("currency", cur),
                            assessment["account_id"],
                            _dumps(assessment.get("evidence_ids", [])),
                            int(assessment["exposure_minor"]),
                        ),
                    )
        except Exception as exc:
            raise PersistenceError(f"Failed to persist run '{run_id}': {exc}") from exc

        return (f"sqlite://runs/{run_id}",)
