"""SQLite repository enforcing STRATUM lineage, history, and audit guarantees."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..errors import ConflictError, DuplicateRecordError, NotFoundError

_VALID_DECISIONS = frozenset({"approve", "clear"})
_VALID_EVIDENCE_SOURCES = frozenset({"afce_evidence", "identifier_associations"})


def _dumps(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), sort_keys=True)


class LineageRepository:
    """Persistent repository for datasets, runs, ML/AFCE lineage, cases, and audits."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def _insert_or_check_conflict(
        self,
        table: str,
        pk_cols: tuple[str, ...],
        row: dict[str, Any],
    ) -> None:
        cols = tuple(row.keys())
        placeholders = ", ".join("?" for _ in cols)
        sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({placeholders})"
        try:
            self._conn.execute(sql, tuple(row[c] for c in cols))
        except sqlite3.IntegrityError as exc:
            where = " AND ".join(f"{c} = ?" for c in pk_cols)
            existing = self._conn.execute(
                f"SELECT {', '.join(cols)} FROM {table} WHERE {where}",
                tuple(row[c] for c in pk_cols),
            ).fetchone()
            if existing is None:
                raise NotFoundError(f"Foreign key or constraint violation in {table}: {exc}") from exc
            existing_dict = dict(existing)
            if existing_dict == row:
                raise DuplicateRecordError(f"Duplicate identical record in {table}") from exc
            raise ConflictError(f"Conflicting record for key {pk_cols} in {table}") from exc

    # --- Datasets, snapshots, and runs ---

    def create_dataset(self, dataset_id: str, created_at: str) -> None:
        with self._conn:
            self._insert_or_check_conflict(
                "datasets",
                ("dataset_id",),
                {"dataset_id": dataset_id, "created_at": created_at},
            )

    def create_snapshot(
        self, dataset_id: str, snapshot_id: str, as_of: str, currency: str
    ) -> None:
        with self._conn:
            self._insert_or_check_conflict(
                "snapshots",
                ("dataset_id", "snapshot_id"),
                {
                    "dataset_id": dataset_id,
                    "snapshot_id": snapshot_id,
                    "as_of": as_of,
                    "currency": currency,
                },
            )

    def create_run(
        self,
        run_id: str,
        dataset_id: str,
        snapshot_id: str,
        currency: str,
        status: str,
        created_at: str,
    ) -> None:
        with self._conn:
            self._insert_or_check_conflict(
                "investigation_runs",
                ("run_id",),
                {
                    "run_id": run_id,
                    "dataset_id": dataset_id,
                    "snapshot_id": snapshot_id,
                    "currency": currency,
                    "status": status,
                    "created_at": created_at,
                },
            )

    # --- Historical risk scores ---

    def insert_risk_score(
        self,
        *,
        score_id: str,
        dataset_id: str,
        snapshot_id: str,
        run_id: str,
        currency: str,
        account_id: str,
        model_version: str,
        score: float,
        as_of: str,
    ) -> None:
        with self._conn:
            self._insert_or_check_conflict(
                "risk_scores",
                ("score_id",),
                {
                    "score_id": score_id,
                    "dataset_id": dataset_id,
                    "snapshot_id": snapshot_id,
                    "run_id": run_id,
                    "currency": currency,
                    "account_id": account_id,
                    "model_version": model_version,
                    "score": float(score),
                    "as_of": as_of,
                },
            )

    def get_risk_score_at(
        self, *, dataset_id: str, account_id: str, as_of: str
    ) -> dict[str, Any] | None:
        """Return latest score at or before ``as_of``; returns None if missing (never 0.0)."""
        row = self._conn.execute(
            """
            SELECT * FROM risk_scores
            WHERE dataset_id = ? AND account_id = ? AND as_of <= ?
            ORDER BY as_of DESC
            LIMIT 1
            """,
            (dataset_id, account_id, as_of),
        ).fetchone()
        return dict(row) if row is not None else None

    def list_risk_score_history(
        self, *, dataset_id: str, account_id: str
    ) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT * FROM risk_scores
            WHERE dataset_id = ? AND account_id = ?
            ORDER BY as_of DESC
            """,
            (dataset_id, account_id),
        ).fetchall()
        return [dict(r) for r in rows]

    # --- AFCE results, SearchMetrics, and separated evidence ---

    def insert_afce_result(
        self,
        *,
        run_id: str,
        dataset_id: str,
        snapshot_id: str,
        currency: str,
        allocation_ids: list[str],
        evidence_ids: list[str],
        budget_exhausted: bool,
        lineage_ring_ids: dict[str, str],
    ) -> None:
        with self._conn:
            self._insert_or_check_conflict(
                "afce_results",
                ("run_id",),
                {
                    "run_id": run_id,
                    "dataset_id": dataset_id,
                    "snapshot_id": snapshot_id,
                    "currency": currency,
                    "allocation_ids_json": _dumps(allocation_ids),
                    "evidence_ids_json": _dumps(evidence_ids),
                    "budget_exhausted": 1 if budget_exhausted else 0,
                    "lineage_ring_ids_json": _dumps(lineage_ring_ids),
                },
            )

    def insert_search_metrics(
        self,
        *,
        run_id: str,
        dataset_id: str,
        snapshot_id: str,
        currency: str,
        explored: int,
        pruned: int,
        elapsed_ms: int,
    ) -> None:
        with self._conn:
            self._insert_or_check_conflict(
                "search_metrics",
                ("run_id",),
                {
                    "run_id": run_id,
                    "dataset_id": dataset_id,
                    "snapshot_id": snapshot_id,
                    "currency": currency,
                    "explored": explored,
                    "pruned": pruned,
                    "elapsed_ms": elapsed_ms,
                },
            )

    def get_search_metrics(self, run_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM search_metrics WHERE run_id = ?", (run_id,)
        ).fetchone()
        return dict(row) if row is not None else None

    def insert_evidence(
        self,
        *,
        dataset_id: str,
        snapshot_id: str,
        run_id: str,
        currency: str,
        evidence_source: str,
        evidence_id: str,
        transaction_ids: list[str],
        observed_at: str,
    ) -> None:
        if evidence_source not in _VALID_EVIDENCE_SOURCES:
            raise ValueError(f"Unsupported evidence_source: {evidence_source!r}")
        with self._conn:
            self._insert_or_check_conflict(
                "evidence_records",
                ("dataset_id", "snapshot_id", "run_id", "evidence_source", "evidence_id"),
                {
                    "dataset_id": dataset_id,
                    "snapshot_id": snapshot_id,
                    "run_id": run_id,
                    "currency": currency,
                    "evidence_source": evidence_source,
                    "evidence_id": evidence_id,
                    "transaction_ids_json": _dumps(transaction_ids),
                    "observed_at": observed_at,
                },
            )

    def list_evidence(
        self, *, dataset_id: str, snapshot_id: str, run_id: str, evidence_source: str
    ) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT * FROM evidence_records
            WHERE dataset_id = ? AND snapshot_id = ? AND run_id = ? AND evidence_source = ?
            ORDER BY evidence_id
            """,
            (dataset_id, snapshot_id, run_id, evidence_source),
        ).fetchall()
        return [dict(r) for r in rows]

    # --- Cases, historical case_runs, feedback, and audit ---

    def create_case(
        self,
        *,
        case_id: str,
        dataset_id: str,
        status: str,
        ring_ids: list[str],
        evidence_ids: list[str],
        created_at: str,
        run_id: str | None = None,
    ) -> None:
        with self._conn:
            self._insert_or_check_conflict(
                "cases",
                ("case_id",),
                {
                    "case_id": case_id,
                    "dataset_id": dataset_id,
                    "status": status,
                    "current_run_id": run_id,
                    "ring_ids_json": _dumps(ring_ids),
                    "evidence_ids_json": _dumps(evidence_ids),
                    "created_at": created_at,
                },
            )
            if run_id is not None:
                self._conn.execute(
                    """
                    INSERT INTO case_runs (case_id, run_id, is_current, linked_at)
                    VALUES (?, ?, 1, ?)
                    """,
                    (case_id, run_id, created_at),
                )

    def attach_run_to_case(
        self, *, case_id: str, run_id: str, linked_at: str, make_current: bool = True
    ) -> None:
        """Link a new run to a case while preserving all historical case_runs rows."""
        with self._conn:
            if make_current:
                self._conn.execute(
                    "UPDATE case_runs SET is_current = 0 WHERE case_id = ?", (case_id,)
                )
                self._conn.execute(
                    "UPDATE cases SET current_run_id = ? WHERE case_id = ?",
                    (run_id, case_id),
                )
            self._conn.execute(
                """
                INSERT INTO case_runs (case_id, run_id, is_current, linked_at)
                VALUES (?, ?, ?, ?)
                """,
                (case_id, run_id, 1 if make_current else 0, linked_at),
            )

    def list_case_runs(self, case_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT * FROM case_runs WHERE case_id = ? ORDER BY linked_at ASC, run_id ASC
            """,
            (case_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def record_feedback(
        self,
        *,
        feedback_id: str,
        audit_event_id: str,
        case_id: str,
        decision: str,
        authenticated_reviewer_id: str,
        reviewed_at: str,
    ) -> None:
        """Atomically persist feedback (approve/clear) and its mandatory audit event."""
        if decision not in _VALID_DECISIONS:
            raise ValueError(f"Invalid feedback decision: {decision!r}; expected 'approve' or 'clear'")
        with self._conn:
            self._insert_or_check_conflict(
                "feedback",
                ("feedback_id",),
                {
                    "feedback_id": feedback_id,
                    "case_id": case_id,
                    "decision": decision,
                    "reviewer_id": authenticated_reviewer_id,
                    "reviewed_at": reviewed_at,
                },
            )
            self._insert_or_check_conflict(
                "audit_events",
                ("event_id",),
                {
                    "event_id": audit_event_id,
                    "case_id": case_id,
                    "actor_id": authenticated_reviewer_id,
                    "action": f"feedback.{decision}",
                    "timestamp": reviewed_at,
                },
            )

    def list_audit_events(self, case_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM audit_events WHERE case_id = ? ORDER BY timestamp ASC, event_id ASC",
            (case_id,),
        ).fetchall()
        return [dict(r) for r in rows]
