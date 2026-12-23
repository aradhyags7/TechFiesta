"""Read-only SQLite queries for the STRATUM v1 Read API."""

from __future__ import annotations

import base64
import json
import sqlite3
from typing import Any

MAX_PAGE_SIZE = 100
DEFAULT_PAGE_SIZE = 20


class InvalidCursorError(ValueError):
    """Raised when a pagination cursor cannot be decoded or validated."""


def encode_case_cursor(created_at: str, case_id: str) -> str:
    raw = json.dumps({"created_at": created_at, "case_id": case_id}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")


def decode_case_cursor(cursor: str) -> tuple[str, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        data = json.loads(raw)
        created_at = data["created_at"]
        case_id = data["case_id"]
        if not isinstance(created_at, str) or not created_at or not isinstance(case_id, str) or not case_id:
            raise ValueError("cursor fields must be non-empty strings")
        return created_at, case_id
    except Exception as exc:
        raise InvalidCursorError("Malformed pagination cursor") from exc


class ReadQueryRepository:
    """Dataset- and lineage-scoped read queries backed by SQLite."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def list_cases(
        self,
        *,
        limit: int = DEFAULT_PAGE_SIZE,
        cursor: str | None = None,
        dataset_id: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        if limit < 1:
            raise ValueError("limit must be >= 1")
        page_size = min(limit, MAX_PAGE_SIZE)

        clauses: list[str] = []
        params: list[Any] = []
        if dataset_id is not None:
            clauses.append("dataset_id = ?")
            params.append(dataset_id)
        if cursor is not None:
            c_created_at, c_case_id = decode_case_cursor(cursor)
            clauses.append("(created_at < ? OR (created_at = ? AND case_id < ?))")
            params.extend([c_created_at, c_created_at, c_case_id])

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT * FROM cases
            {where}
            ORDER BY created_at DESC, case_id DESC
            LIMIT ?
        """
        params.append(page_size + 1)
        rows = self._conn.execute(sql, params).fetchall()
        has_more = len(rows) > page_size
        page_rows = rows[:page_size]
        items = [self._case_row(r) for r in page_rows]
        next_cursor = (
            encode_case_cursor(page_rows[-1]["created_at"], page_rows[-1]["case_id"])
            if has_more and page_rows
            else None
        )
        return items, next_cursor

    def get_case(self, case_id: str) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
        return self._case_row(row) if row is not None else None

    @staticmethod
    def _case_row(row: sqlite3.Row) -> dict[str, Any]:
        item: dict[str, Any] = {
            "schema_version": "1.0.0",
            "case_id": row["case_id"],
            "ring_ids": json.loads(row["ring_ids_json"]),
            "evidence_ids": json.loads(row["evidence_ids_json"]),
            "status": row["status"],
        }
        if row["current_run_id"] is not None:
            item["run_id"] = row["current_run_id"]
        return item

    def list_snapshots(self, *, dataset_id: str | None = None) -> list[dict[str, Any]]:
        if dataset_id is not None:
            rows = self._conn.execute(
                "SELECT * FROM snapshots WHERE dataset_id = ? ORDER BY as_of DESC, snapshot_id DESC",
                (dataset_id,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM snapshots ORDER BY dataset_id ASC, as_of DESC, snapshot_id DESC"
            ).fetchall()
        return [
            {
                "schema_version": "1.0.0",
                "dataset_id": r["dataset_id"],
                "snapshot_id": r["snapshot_id"],
                "graph_id": f"graph-{r['dataset_id']}-{r['snapshot_id']}",
                "as_of": r["as_of"],
                "currency": r["currency"],
            }
            for r in rows
        ]

    def list_rings(
        self, *, snapshot_id: str, dataset_id: str | None = None
    ) -> list[dict[str, Any]]:
        if dataset_id is not None:
            rows = self._conn.execute(
                "SELECT * FROM candidate_rings WHERE dataset_id = ? AND snapshot_id = ? ORDER BY score DESC, ring_id ASC",
                (dataset_id, snapshot_id),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM candidate_rings WHERE snapshot_id = ? ORDER BY score DESC, ring_id ASC",
                (snapshot_id,),
            ).fetchall()
        return [
            {
                "schema_version": "1.0.0",
                "dataset_id": r["dataset_id"],
                "snapshot_id": r["snapshot_id"],
                "run_id": r["run_id"],
                "currency": r["currency"],
                "ring_id": r["ring_id"],
                "account_ids": json.loads(r["account_ids_json"]),
                "score": r["score"],
            }
            for r in rows
        ]

    def list_ring_roles(
        self, *, ring_id: str, snapshot_id: str, dataset_id: str | None = None
    ) -> list[dict[str, Any]]:
        if dataset_id is not None:
            rows = self._conn.execute(
                """
                SELECT * FROM account_roles
                WHERE dataset_id = ? AND snapshot_id = ? AND ring_id = ?
                ORDER BY account_id ASC
                """,
                (dataset_id, snapshot_id, ring_id),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT * FROM account_roles
                WHERE snapshot_id = ? AND ring_id = ?
                ORDER BY account_id ASC
                """,
                (snapshot_id, ring_id),
            ).fetchall()
        return [{"schema_version": "1.0.0", **dict(r)} for r in rows]

    def list_ring_timelines(
        self, *, ring_id: str, dataset_id: str | None = None
    ) -> list[dict[str, Any]]:
        if dataset_id is not None:
            rows = self._conn.execute(
                "SELECT * FROM timelines WHERE dataset_id = ? AND ring_id = ? ORDER BY snapshot_id ASC",
                (dataset_id, ring_id),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM timelines WHERE ring_id = ? ORDER BY snapshot_id ASC",
                (ring_id,),
            ).fetchall()
        return [
            {
                "schema_version": "1.0.0",
                "dataset_id": r["dataset_id"],
                "snapshot_id": r["snapshot_id"],
                "run_id": r["run_id"],
                "ring_id": r["ring_id"],
                "snapshot_ids": json.loads(r["snapshot_ids_json"]),
            }
            for r in rows
        ]

    def get_risk_scores(
        self,
        *,
        account_ids: list[str],
        as_of: str,
        dataset_id: str,
    ) -> list[dict[str, Any]]:
        """Return historical score per account at or before ``as_of``; score=None if missing."""
        results: list[dict[str, Any]] = []
        for account_id in account_ids:
            row = self._conn.execute(
                """
                SELECT * FROM risk_scores
                WHERE dataset_id = ? AND account_id = ? AND as_of <= ?
                ORDER BY as_of DESC
                LIMIT 1
                """,
                (dataset_id, account_id, as_of),
            ).fetchone()
            if row is None:
                results.append(
                    {
                        "dataset_id": dataset_id,
                        "account_id": account_id,
                        "as_of": as_of,
                        "status": "missing",
                        "score": None,
                    }
                )
            else:
                results.append(
                    {
                        "schema_version": "1.0.0",
                        "score_id": row["score_id"],
                        "dataset_id": row["dataset_id"],
                        "snapshot_id": row["snapshot_id"],
                        "run_id": row["run_id"],
                        "currency": row["currency"],
                        "account_id": row["account_id"],
                        "model_version": row["model_version"],
                        "score": row["score"],
                        "as_of": row["as_of"],
                        "status": "present",
                    }
                )
        return results

    def get_afce_analysis(self, run_id: str) -> dict[str, Any] | None:
        result_row = self._conn.execute(
            "SELECT * FROM afce_results WHERE run_id = ?", (run_id,)
        ).fetchone()
        if result_row is None:
            return None
        metrics_row = self._conn.execute(
            "SELECT * FROM search_metrics WHERE run_id = ?", (run_id,)
        ).fetchone()
        bystanders = self._conn.execute(
            "SELECT * FROM bystander_assessments WHERE run_id = ? ORDER BY account_id ASC",
            (run_id,),
        ).fetchall()
        return {
            "schema_version": "1.0.0",
            "run_id": result_row["run_id"],
            "dataset_id": result_row["dataset_id"],
            "snapshot_id": result_row["snapshot_id"],
            "currency": result_row["currency"],
            "result": {
                "allocation_ids": json.loads(result_row["allocation_ids_json"]),
                "evidence_ids": json.loads(result_row["evidence_ids_json"]),
                "budget_exhausted": bool(result_row["budget_exhausted"]),
                "lineage_ring_ids": json.loads(result_row["lineage_ring_ids_json"]),
            },
            "metrics": (
                {
                    "schema_version": "1.0.0",
                    "run_id": result_row["run_id"],
                    "explored": metrics_row["explored"],
                    "pruned": metrics_row["pruned"],
                    "elapsed_ms": metrics_row["elapsed_ms"],
                }
                if metrics_row is not None
                else None
            ),
            "bystander_assessments": [
                {
                    "schema_version": "1.0.0",
                    "run_id": result_row["run_id"],
                    "account_id": b["account_id"],
                    "evidence_ids": json.loads(b["evidence_ids_json"]),
                    "exposure_minor": b["exposure_minor"],
                    "currency": b["currency"],
                    "review_required": bool(b["review_required"]),
                }
                for b in bystanders
            ],
        }

    def get_evidence_by_ids(
        self, *, evidence_ids: list[str], dataset_id: str | None = None
    ) -> list[dict[str, Any]]:
        if not evidence_ids:
            return []
        placeholders = ", ".join("?" for _ in evidence_ids)
        params: list[Any] = list(evidence_ids)
        extra = ""
        if dataset_id is not None:
            extra = " AND dataset_id = ?"
            params.append(dataset_id)
        rows = self._conn.execute(
            f"SELECT * FROM evidence_records WHERE evidence_id IN ({placeholders}){extra} ORDER BY evidence_source, evidence_id",
            params,
        ).fetchall()
        return [
            {
                "schema_version": "1.0.0",
                "dataset_id": r["dataset_id"],
                "snapshot_id": r["snapshot_id"],
                "run_id": r["run_id"],
                "currency": r["currency"],
                "evidence_source": r["evidence_source"],
                "evidence_id": r["evidence_id"],
                "transaction_ids": json.loads(r["transaction_ids_json"]),
                "observed_at": r["observed_at"],
            }
            for r in rows
        ]

    def list_network_links(self, *, dataset_id: str | None = None) -> list[dict[str, Any]]:
        if dataset_id is not None:
            rows = self._conn.execute(
                "SELECT * FROM network_links WHERE dataset_id = ? ORDER BY link_id ASC",
                (dataset_id,),
            ).fetchall()
        else:
            rows = self._conn.execute("SELECT * FROM network_links ORDER BY link_id ASC").fetchall()
        return [
            {
                "schema_version": "1.0.0",
                "link_id": r["link_id"],
                "dataset_id": r["dataset_id"],
                "snapshot_id": r["snapshot_id"],
                "run_id": r["run_id"],
                "source_ring_id": r["source_ring_id"],
                "target_ring_id": r["target_ring_id"],
                "kind": r["kind"],
                "evidence_ids": json.loads(r["evidence_ids_json"]),
            }
            for r in rows
        ]

    def list_operations(self, *, dataset_id: str | None = None) -> list[dict[str, Any]]:
        if dataset_id is not None:
            rows = self._conn.execute(
                "SELECT * FROM operations WHERE dataset_id = ? ORDER BY operation_id ASC",
                (dataset_id,),
            ).fetchall()
        else:
            rows = self._conn.execute("SELECT * FROM operations ORDER BY operation_id ASC").fetchall()
        return [
            {
                "schema_version": "1.0.0",
                "operation_id": r["operation_id"],
                "dataset_id": r["dataset_id"],
                "snapshot_id": r["snapshot_id"],
                "run_id": r["run_id"],
                "ring_ids": json.loads(r["ring_ids_json"]),
                "evidence_ids": json.loads(r["evidence_ids_json"]),
            }
            for r in rows
        ]

    def list_event_generations(self, *, run_id: str | None = None) -> list[dict[str, Any]]:
        if run_id is not None:
            rows = self._conn.execute(
                "SELECT generation, run_id, created_at FROM event_generations WHERE run_id = ? ORDER BY generation ASC",
                (run_id,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT generation, run_id, created_at FROM event_generations ORDER BY generation ASC"
            ).fetchall()
        return [dict(r) for r in rows]

    def list_case_audit_events(self, case_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM audit_events WHERE case_id = ? ORDER BY timestamp ASC, event_id ASC",
            (case_id,),
        ).fetchall()
        return [
            {
                "schema_version": "1.0.0",
                "event_id": r["event_id"],
                "case_id": r["case_id"],
                "actor_id": r["actor_id"],
                "action": r["action"],
                "timestamp": r["timestamp"],
            }
            for r in rows
        ]

    def get_case_report(self, case_id: str) -> dict[str, Any] | None:
        """Build a deterministic ``investigation/report`` v1 from persisted data only."""
        import datetime as dt

        case = self.get_case(case_id)
        if case is None:
            return None

        evidence_ids = set(case["evidence_ids"])
        run_id = case.get("run_id")
        afce_note = "no AFCE run attached"
        if run_id is not None:
            afce = self.get_afce_analysis(run_id)
            if afce is not None:
                evidence_ids.update(afce["result"]["evidence_ids"])
                metrics = afce.get("metrics")
                if metrics is not None:
                    afce_note = (
                        f"AFCE run {run_id} (explored={metrics['explored']}, "
                        f"pruned={metrics['pruned']}, elapsed_ms={metrics['elapsed_ms']}, "
                        f"budget_exhausted={afce['result']['budget_exhausted']})"
                    )
                else:
                    afce_note = f"AFCE run {run_id} (metrics unavailable)"
            else:
                afce_note = f"AFCE run {run_id} (results unavailable)"

        audits = self.list_case_audit_events(case_id)
        sorted_evidence = sorted(evidence_ids)
        summary = (
            f"Case {case_id} (status={case['status']}, "
            f"rings={len(case['ring_ids'])}, "
            f"evidence={len(sorted_evidence)}, "
            f"audit_events={len(audits)}): {afce_note}."
        )
        return {
            "schema_version": "1.0.0",
            "case_id": case_id,
            "evidence_ids": sorted_evidence,
            "summary": summary,
            "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
