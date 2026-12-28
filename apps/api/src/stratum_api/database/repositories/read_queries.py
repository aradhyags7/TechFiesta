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
        reason_map: dict[str, dict[str, Any]] = {}
        try:
            reason_rows = self._conn.execute(
                "SELECT account_id, outlook, reasons_json, uncertainties_json "
                "FROM bystander_reasons WHERE run_id = ?",
                (run_id,),
            ).fetchall()
            for rr in reason_rows:
                entry: dict[str, Any] = {
                    "reasons": json.loads(rr["reasons_json"]),
                    "uncertainties": json.loads(rr["uncertainties_json"]),
                }
                if rr["outlook"] is not None:
                    entry["outlook"] = rr["outlook"]
                reason_map[str(rr["account_id"])] = entry
        except sqlite3.OperationalError:
            pass
        import platform

        return {
            "schema_version": "1.0.0",
            "run_id": result_row["run_id"],
            "dataset_id": result_row["dataset_id"],
            "snapshot_id": result_row["snapshot_id"],
            "currency": result_row["currency"],
            "run_context": {
                "engine": "stratum-cli",
                "adapter_version": 4,
                "platform": platform.system(),
                "python_version": platform.python_version(),
                "dataset_id": result_row["dataset_id"],
                "snapshot_id": result_row["snapshot_id"],
                "currency": result_row["currency"],
            },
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
                    **(
                        reason_map.get(b["account_id"], {})
                    ),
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

    def list_fingerprints(
        self,
        *,
        dataset_id: str | None = None,
        snapshot_id: str | None = None,
        ring_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if dataset_id is not None:
            clauses.append("dataset_id = ?")
            params.append(dataset_id)
        if snapshot_id is not None:
            clauses.append("snapshot_id = ?")
            params.append(snapshot_id)
        if ring_id is not None:
            clauses.append("ring_id = ?")
            params.append(ring_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._conn.execute(
            f"SELECT * FROM fingerprints{where} ORDER BY snapshot_id ASC, ring_id ASC",
            params,
        ).fetchall()
        return [
            {
                "schema_version": "1.0.0",
                "dataset_id": r["dataset_id"],
                "snapshot_id": r["snapshot_id"],
                "run_id": r["run_id"],
                "currency": r["currency"],
                "ring_id": r["ring_id"],
                "descriptor_version": r["descriptor_version"],
                "vector": json.loads(r["vector_json"]),
                "descriptors": json.loads(r["descriptors_json"]),
                "budget_exhausted": bool(r["budget_exhausted"]),
                "as_of": r["as_of"],
            }
            for r in rows
        ]

    def list_ring_emergence(
        self,
        *,
        ring_id: str,
        dataset_id: str | None = None,
        cutoff: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses = [
            "ring_id = ?",
            "estimated_at IS NOT NULL",
            "detected_at IS NOT NULL",
        ]
        params: list[Any] = [ring_id]
        if dataset_id is not None:
            clauses.append("dataset_id = ?")
            params.append(dataset_id)
        if cutoff is not None:
            clauses.append("detected_at <= ?")
            params.append(cutoff)
        rows = self._conn.execute(
            f"SELECT * FROM emergence_records WHERE {' AND '.join(clauses)} ORDER BY detected_at ASC, snapshot_id ASC",
            params,
        ).fetchall()
        return [
            {
                "schema_version": "1.0.0",
                "dataset_id": r["dataset_id"],
                "snapshot_id": r["snapshot_id"],
                "run_id": r["run_id"],
                "currency": r["currency"],
                "ring_id": r["ring_id"],
                "first_seen_at": r["first_seen_at"],
                "estimated_at": r["estimated_at"],
                "detected_at": r["detected_at"],
                "snapshot_ids": json.loads(r["snapshot_ids_json"]),
                "details": json.loads(r["details_json"]),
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

    def list_case_explanations(self, case_id: str) -> list[dict[str, Any]]:
        """Build contract-valid v1 explanations strictly from persisted case/run facts."""
        case = self.get_case(case_id)
        if case is None:
            return []
        run_id = case.get("run_id")
        ring_ids = list(dict.fromkeys(case.get("ring_ids") or []))
        evidence_ids = sorted(set(case.get("evidence_ids") or []))
        if not run_id and not evidence_ids:
            return []

        parts = [f"Case {case_id} (status={case['status']}, rings={len(ring_ids)}, evidence={len(evidence_ids)})"]
        if run_id:
            metrics = self._conn.execute(
                "SELECT explored, pruned, elapsed_ms FROM search_metrics WHERE run_id = ? LIMIT 1",
                (run_id,),
            ).fetchone()
            if metrics is not None:
                parts.append(
                    f"AFCE run {run_id}: explored={int(metrics[0])}, pruned={int(metrics[1])}, elapsed_ms={int(metrics[2])}"
                )
            else:
                parts.append(f"Linked run {run_id}")
        text = "; ".join(parts) + "."
        return [
            {
                "schema_version": "1.0.0",
                "case_id": case_id,
                "evidence_ids": evidence_ids,
                "text": text,
            }
        ]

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

    def list_snapshot_transactions(
        self, *, dataset_id: str, snapshot_id: str, as_of: str
    ) -> list[dict[str, Any]]:
        """Return persisted synthetic transactions belonging strictly to one snapshot.

        Legacy rows with ``snapshot_id IS NULL`` are intentionally excluded.
        """
        rows = self._conn.execute(
            "SELECT dataset_id, snapshot_id, transaction_id, source_account_id, "
            "destination_account_id, amount_minor, currency, timestamp, channel "
            "FROM transactions "
            "WHERE dataset_id = ? AND snapshot_id = ? AND timestamp <= ? "
            "ORDER BY timestamp ASC, transaction_id ASC",
            (dataset_id, snapshot_id, as_of),
        ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            item: dict[str, Any] = {
                "schema_version": "1.0.0",
                "dataset_id": r["dataset_id"],
                "snapshot_id": r["snapshot_id"],
                "transaction_id": r["transaction_id"],
                "source_account_id": r["source_account_id"],
                "destination_account_id": r["destination_account_id"],
                "amount_minor": int(r["amount_minor"]),
                "currency": r["currency"],
                "timestamp": r["timestamp"],
            }
            if r["channel"] is not None:
                item["channel"] = r["channel"]
            out.append(item)
        return out

    def list_transactions(
        self,
        *,
        dataset_id: str,
        snapshot_id: str | None = None,
        account_id: str | None = None,
        transaction_ids: list[str] | None = None,
        limit: int = DEFAULT_PAGE_SIZE,
        cursor: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        """Return canonical ``domain/transaction`` v1 records with keyset pagination."""
        import base64
        import hashlib

        if not isinstance(dataset_id, str) or not dataset_id.strip():
            raise ValueError("Missing required query parameter 'dataset_id'")
        dataset_id = dataset_id.strip()
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 200:
            raise ValueError("Query parameter 'limit' must be an integer between 1 and 200")

        ds_row = self._conn.execute(
            "SELECT 1 FROM datasets WHERE dataset_id = ?", (dataset_id,)
        ).fetchone()
        if ds_row is None:
            raise LookupError(f"Dataset '{dataset_id}' not found")

        cutoff: str | None = None
        if snapshot_id is not None:
            snapshot_id = snapshot_id.strip() or None
        if snapshot_id is not None:
            snap_row = self._conn.execute(
                "SELECT as_of FROM snapshots WHERE dataset_id = ? AND snapshot_id = ?",
                (dataset_id, snapshot_id),
            ).fetchone()
            if snap_row is None:
                raise LookupError(
                    f"Snapshot '{snapshot_id}' not found in dataset '{dataset_id}'"
                )
            cutoff = str(snap_row[0])

        if account_id is not None:
            account_id = account_id.strip() or None

        clean_ids: list[str] = []
        if transaction_ids:
            seen_ids: set[str] = set()
            for raw_id in transaction_ids:
                tid = raw_id.strip()
                if tid and tid not in seen_ids:
                    seen_ids.add(tid)
                    clean_ids.append(tid)
                    if len(clean_ids) >= 200:
                        break
        if clean_ids:
            placeholders = ",".join("?" for _ in clean_ids)
            where_parts = ["dataset_id = ?", f"transaction_id IN ({placeholders})"]
            id_params: list[Any] = [dataset_id, *clean_ids]
            if cutoff is not None:
                where_parts.append("timestamp <= ?")
                id_params.append(cutoff)
            sql = (
                "SELECT dataset_id, transaction_id, source_account_id, destination_account_id, "
                "amount_minor, currency, timestamp, channel, schema_version "
                "FROM transactions "
                f"WHERE {' AND '.join(where_parts)} "
                "ORDER BY timestamp DESC, transaction_id DESC"
            )
            rows = self._conn.execute(sql, tuple(id_params)).fetchall()
            items = [
                {
                    "dataset_id": r["dataset_id"],
                    "transaction_id": r["transaction_id"],
                    "source_account_id": r["source_account_id"],
                    "destination_account_id": r["destination_account_id"],
                    "amount_minor": int(r["amount_minor"]),
                    "currency": r["currency"],
                    "timestamp": r["timestamp"],
                    "channel": r["channel"],
                    "schema_version": r["schema_version"],
                }
                for r in rows
            ]
            return items, None

        filter_payload = json.dumps(
            [dataset_id, snapshot_id, account_id], separators=(",", ":")
        ).encode("utf-8")
        filter_digest = hashlib.sha256(filter_payload).hexdigest()[:16]

        after_ts: str | None = None
        after_tx_id: str | None = None
        if cursor is not None and cursor != "":
            try:
                padded = cursor + "=" * (-len(cursor) % 4)
                decoded = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
            except Exception as exc:
                raise InvalidCursorError("Malformed transaction pagination cursor") from exc
            if not isinstance(decoded, dict) or set(decoded.keys()) != {"k", "f"}:
                raise InvalidCursorError("Invalid transaction pagination cursor structure")
            if decoded["f"] != filter_digest:
                raise InvalidCursorError("Pagination cursor does not match request filters")
            key = decoded["k"]
            if (
                not isinstance(key, list)
                or len(key) != 2
                or not all(isinstance(v, str) and v for v in key)
                or not key[0].endswith("Z")
            ):
                raise InvalidCursorError("Invalid transaction pagination cursor key")
            after_ts, after_tx_id = key[0], key[1]

        if account_id is not None:
            where_tail = []
            params: list[Any] = [dataset_id, account_id, dataset_id, account_id]
            if cutoff is not None:
                where_tail.append("timestamp <= ?")
                params.append(cutoff)
            if after_ts is not None and after_tx_id is not None:
                where_tail.append("(timestamp > ? OR (timestamp = ? AND transaction_id > ?))")
                params.extend([after_ts, after_ts, after_tx_id])
            tail_sql = (" WHERE " + " AND ".join(where_tail)) if where_tail else ""
            sql = (
                "SELECT dataset_id, transaction_id, source_account_id, destination_account_id, "
                "amount_minor, currency, timestamp, channel, schema_version FROM ("
                "  SELECT dataset_id, transaction_id, source_account_id, destination_account_id, "
                "         amount_minor, currency, timestamp, channel, schema_version "
                "  FROM transactions WHERE dataset_id = ? AND source_account_id = ? "
                "  UNION "
                "  SELECT dataset_id, transaction_id, source_account_id, destination_account_id, "
                "         amount_minor, currency, timestamp, channel, schema_version "
                "  FROM transactions WHERE dataset_id = ? AND destination_account_id = ?"
                ")"
                + tail_sql
                + " ORDER BY timestamp ASC, transaction_id ASC LIMIT ?"
            )
            params.append(limit + 1)
        else:
            clauses = ["dataset_id = ?"]
            params = [dataset_id]
            if cutoff is not None:
                clauses.append("timestamp <= ?")
                params.append(cutoff)
            if after_ts is not None and after_tx_id is not None:
                clauses.append("(timestamp > ? OR (timestamp = ? AND transaction_id > ?))")
                params.extend([after_ts, after_ts, after_tx_id])
            sql = (
                "SELECT dataset_id, transaction_id, source_account_id, destination_account_id, "
                "amount_minor, currency, timestamp, channel, schema_version "
                "FROM transactions WHERE "
                + " AND ".join(clauses)
                + " ORDER BY timestamp ASC, transaction_id ASC LIMIT ?"
            )
            params.append(limit + 1)

        rows = self._conn.execute(sql, params).fetchall()
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        items: list[dict[str, Any]] = []
        for row in page_rows:
            item: dict[str, Any] = {
                "schema_version": row[8],
                "dataset_id": row[0],
                "transaction_id": row[1],
                "source_account_id": row[2],
                "destination_account_id": row[3],
                "amount_minor": int(row[4]),
                "currency": row[5],
                "timestamp": row[6],
            }
            if row[7] is not None:
                item["channel"] = row[7]
            items.append(item)

        next_cursor: str | None = None
        if has_more and page_rows:
            last = page_rows[-1]
            token = json.dumps(
                {"k": [last[6], last[1]], "f": filter_digest}, separators=(",", ":")
            ).encode("utf-8")
            next_cursor = base64.urlsafe_b64encode(token).decode("ascii").rstrip("=")
        return items, next_cursor

    def list_allocations(
        self,
        *,
        run_id: str,
        dataset_id: str | None = None,
        snapshot_id: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        """Return persisted AFCE allocation rows from ``afce_allocations``."""
        import base64
        import hashlib

        if not isinstance(run_id, str) or not run_id.strip():
            raise ValueError("Missing required query parameter 'run_id'")
        run_id = run_id.strip()
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 200:
            raise ValueError("Query parameter 'limit' must be an integer between 1 and 200")

        run_row = self._conn.execute(
            "SELECT dataset_id, snapshot_id FROM investigation_runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        if run_row is None:
            raise LookupError(f"Investigation run '{run_id}' not found")

        if dataset_id is not None:
            dataset_id = dataset_id.strip() or None
        if snapshot_id is not None:
            snapshot_id = snapshot_id.strip() or None

        filter_payload = json.dumps(
            [run_id, dataset_id, snapshot_id], separators=(",", ":")
        ).encode("utf-8")
        filter_digest = hashlib.sha256(filter_payload).hexdigest()[:16]

        after_alloc_id: str | None = None
        if cursor is not None and cursor != "":
            try:
                padded = cursor + "=" * (-len(cursor) % 4)
                decoded = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
            except Exception as exc:
                raise InvalidCursorError("Malformed allocation pagination cursor") from exc
            if (
                not isinstance(decoded, dict)
                or set(decoded.keys()) != {"k", "f"}
                or decoded["f"] != filter_digest
                or not isinstance(decoded["k"], str)
                or not decoded["k"]
            ):
                raise InvalidCursorError("Invalid or mismatched allocation pagination cursor")
            after_alloc_id = decoded["k"]

        clauses = ["run_id = ?"]
        params: list[Any] = [run_id]
        if dataset_id is not None:
            clauses.append("dataset_id = ?")
            params.append(dataset_id)
        if snapshot_id is not None:
            clauses.append("snapshot_id = ?")
            params.append(snapshot_id)
        if after_alloc_id is not None:
            clauses.append("allocation_id > ?")
            params.append(after_alloc_id)
        params.append(limit + 1)

        rows = self._conn.execute(
            "SELECT dataset_id, snapshot_id, run_id, currency, allocation_id, "
            "transaction_id, observed_minor, attributed_minor, allocation_json "
            "FROM afce_allocations WHERE "
            + " AND ".join(clauses)
            + " ORDER BY allocation_id ASC LIMIT ?",
            params,
        ).fetchall()

        has_more = len(rows) > limit
        page_rows = rows[:limit]
        items: list[dict[str, Any]] = []
        for row in page_rows:
            extra = json.loads(row[8]) if row[8] else {}
            item: dict[str, Any] = dict(extra) if isinstance(extra, dict) else {}
            item.update(
                {
                    "schema_version": item.get("schema_version", "1.0.0"),
                    "dataset_id": row[0],
                    "snapshot_id": row[1],
                    "run_id": row[2],
                    "currency": row[3],
                    "allocation_id": row[4],
                    "transaction_id": row[5],
                    "observed_minor": row[6],
                    "attributed_minor": row[7],
                }
            )
            items.append(item)

        next_cursor: str | None = None
        if has_more and page_rows:
            token = json.dumps(
                {"k": page_rows[-1][4], "f": filter_digest}, separators=(",", ":")
            ).encode("utf-8")
            next_cursor = base64.urlsafe_b64encode(token).decode("ascii").rstrip("=")
        return items, next_cursor

    def get_activity_totals(
        self,
        *,
        dataset_id: str,
        snapshot_id: str | None = None,
    ) -> dict[str, Any]:
        """Aggregate transaction counts, integer minor amounts, and timestamps per currency."""
        if not isinstance(dataset_id, str) or not dataset_id.strip():
            raise ValueError("Missing required query parameter 'dataset_id'")
        dataset_id = dataset_id.strip()

        ds_row = self._conn.execute(
            "SELECT 1 FROM datasets WHERE dataset_id = ?", (dataset_id,)
        ).fetchone()
        if ds_row is None:
            raise LookupError(f"Dataset '{dataset_id}' not found")

        cutoff: str | None = None
        if snapshot_id is not None:
            snapshot_id = snapshot_id.strip() or None
        if snapshot_id is not None:
            snap_row = self._conn.execute(
                "SELECT as_of FROM snapshots WHERE dataset_id = ? AND snapshot_id = ?",
                (dataset_id, snapshot_id),
            ).fetchone()
            if snap_row is None:
                raise LookupError(
                    f"Snapshot '{snapshot_id}' not found in dataset '{dataset_id}'"
                )
            cutoff = str(snap_row[0])

        clauses = ["dataset_id = ?"]
        params: list[Any] = [dataset_id]
        if cutoff is not None:
            clauses.append("timestamp <= ?")
            params.append(cutoff)

        rows = self._conn.execute(
            "SELECT currency, COUNT(*), SUM(amount_minor), MIN(timestamp), MAX(timestamp) "
            "FROM transactions WHERE "
            + " AND ".join(clauses)
            + " GROUP BY currency ORDER BY currency ASC",
            params,
        ).fetchall()

        totals = [
            {
                "currency": row[0],
                "transaction_count": int(row[1]),
                "total_amount_minor": int(row[2]),
                "min_timestamp": row[3],
                "max_timestamp": row[4],
            }
            for row in rows
        ]
        return {
            "schema_version": "1.0.0",
            "dataset_id": dataset_id,
            "snapshot_id": snapshot_id,
            "as_of": cutoff,
            "items": totals,
        }

    def _require_dataset_snapshot(self, dataset_id: str, snapshot_id: str) -> str:
        if not isinstance(dataset_id, str) or not dataset_id.strip():
            raise ValueError("Missing required query parameter 'dataset_id'")
        if not isinstance(snapshot_id, str) or not snapshot_id.strip():
            raise ValueError("Missing required query parameter 'snapshot_id'")
        ds_row = self._conn.execute(
            "SELECT 1 FROM datasets WHERE dataset_id = ?", (dataset_id.strip(),)
        ).fetchone()
        if ds_row is None:
            raise LookupError(f"Dataset '{dataset_id.strip()}' not found")
        snap_row = self._conn.execute(
            "SELECT as_of FROM snapshots WHERE dataset_id = ? AND snapshot_id = ?",
            (dataset_id.strip(), snapshot_id.strip()),
        ).fetchone()
        if snap_row is None:
            raise LookupError(
                f"Snapshot '{snapshot_id.strip()}' not found in dataset '{dataset_id.strip()}'"
            )
        return str(snap_row[0])

    def list_accounts(
        self,
        *,
        dataset_id: str,
        snapshot_id: str,
        limit: int = 50,
        cursor: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        """List distinct accounts visible at ``snapshot_id`` with keyset pagination."""
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 200:
            raise ValueError("Query parameter 'limit' must be an integer between 1 and 200")
        cutoff = self._require_dataset_snapshot(dataset_id, snapshot_id)
        after_id: str | None = None
        if cursor:
            after_id = cursor
        sql = (
            "SELECT account_id FROM ("
            "  SELECT source_account_id AS account_id FROM transactions "
            "  WHERE dataset_id = ? AND timestamp <= ? "
            "  UNION "
            "  SELECT destination_account_id AS account_id FROM transactions "
            "  WHERE dataset_id = ? AND timestamp <= ?"
            ")"
            + (" WHERE account_id > ?" if after_id is not None else "")
            + " ORDER BY account_id ASC LIMIT ?"
        )
        params: list[Any] = [dataset_id, cutoff, dataset_id, cutoff]
        if after_id is not None:
            params.append(after_id)
        params.append(limit + 1)
        rows = self._conn.execute(sql, params).fetchall()
        has_more = len(rows) > limit
        page = rows[:limit]
        items = [
            {
                "schema_version": "1.0.0",
                "dataset_id": dataset_id,
                "snapshot_id": snapshot_id,
                "account_id": str(r[0]),
            }
            for r in page
        ]
        next_cursor = str(page[-1][0]) if has_more and page else None
        return items, next_cursor

    def get_account_detail(
        self,
        *,
        account_id: str,
        dataset_id: str,
        snapshot_id: str,
    ) -> dict[str, Any]:
        """Return persisted risk score, role, and per-currency tx aggregates for one account."""
        cutoff = self._require_dataset_snapshot(dataset_id, snapshot_id)
        tx_rows = self._conn.execute(
            "SELECT currency, "
            "  SUM(CASE WHEN destination_account_id = ? THEN 1 ELSE 0 END), "
            "  SUM(CASE WHEN destination_account_id = ? THEN amount_minor ELSE 0 END), "
            "  SUM(CASE WHEN source_account_id = ? THEN 1 ELSE 0 END), "
            "  SUM(CASE WHEN source_account_id = ? THEN amount_minor ELSE 0 END) "
            "FROM transactions "
            "WHERE dataset_id = ? AND timestamp <= ? "
            "  AND (source_account_id = ? OR destination_account_id = ?) "
            "GROUP BY currency ORDER BY currency ASC",
            (account_id, account_id, account_id, account_id, dataset_id, cutoff, account_id, account_id),
        ).fetchall()

        rs_row = self._conn.execute(
            "SELECT score_id, model_version, score, as_of FROM risk_scores "
            "WHERE dataset_id = ? AND snapshot_id = ? AND account_id = ? LIMIT 1",
            (dataset_id, snapshot_id, account_id),
        ).fetchone()
        role_rows = self._conn.execute(
            "SELECT DISTINCT ring_id, role, confidence FROM account_roles "
            "WHERE dataset_id = ? AND snapshot_id = ? AND account_id = ? "
            "ORDER BY ring_id ASC, role ASC, confidence DESC",
            (dataset_id, snapshot_id, account_id),
        ).fetchall()
        role_row = role_rows[0] if role_rows else None

        if not tx_rows and rs_row is None and not role_rows:
            raise LookupError(
                f"Account '{account_id}' not found in dataset '{dataset_id}' at snapshot '{snapshot_id}'"
            )

        activity_by_currency = [
            {
                "currency": str(r[0]),
                "incoming_count": int(r[1] or 0),
                "incoming_amount_minor": int(r[2] or 0),
                "outgoing_count": int(r[3] or 0),
                "outgoing_amount_minor": int(r[4] or 0),
            }
            for r in tx_rows
        ]
        account_roles = [
            {
                "ring_id": r[0],
                "role": r[1],
                "confidence": float(r[2]),
            }
            for r in role_rows
        ]
        return {
            "schema_version": "1.0.0",
            "dataset_id": dataset_id,
            "snapshot_id": snapshot_id,
            "as_of": cutoff,
            "account_id": account_id,
            "risk_score": (
                {
                    "score_id": rs_row[0],
                    "model_version": rs_row[1],
                    "score": float(rs_row[2]),
                    "as_of": rs_row[3],
                }
                if rs_row is not None
                else None
            ),
            "account_role": account_roles[0] if account_roles else None,
            "account_roles": account_roles,
            "activity_by_currency": activity_by_currency,
        }

    def list_account_counterparties(
        self,
        *,
        account_id: str,
        dataset_id: str,
        snapshot_id: str,
        limit: int = 50,
        cursor: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        """Return deduplicated counterparties with per-currency in/out totals."""
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 200:
            raise ValueError("Query parameter 'limit' must be an integer between 1 and 200")
        # Ensures 404 for unknown/absent accounts.
        self.get_account_detail(
            account_id=account_id, dataset_id=dataset_id, snapshot_id=snapshot_id
        )
        cutoff = self._require_dataset_snapshot(dataset_id, snapshot_id)
        cursor_clause = ""
        cursor_params: list[Any] = []
        if cursor:
            decoded_cp: str | None = None
            decoded_ccy: str | None = None
            try:
                raw_pad = cursor + "=" * (-len(cursor) % 4)
                parsed = json.loads(base64.urlsafe_b64decode(raw_pad.encode("ascii")).decode("utf-8"))
                if (
                    isinstance(parsed, list)
                    and len(parsed) == 2
                    and isinstance(parsed[0], str)
                    and isinstance(parsed[1], str)
                    and parsed[0]
                    and parsed[1]
                ):
                    decoded_cp, decoded_ccy = parsed[0], parsed[1]
            except Exception:
                decoded_cp, decoded_ccy = None, None
            if decoded_cp is not None and decoded_ccy is not None:
                cursor_clause = "HAVING (counterparty_id > ? OR (counterparty_id = ? AND currency > ?)) "
                cursor_params = [decoded_cp, decoded_cp, decoded_ccy]
            else:
                cursor_clause = "HAVING counterparty_id > ? "
                cursor_params = [cursor]

        rows = self._conn.execute(
            "SELECT counterparty_id, currency, "
            "  SUM(in_cnt), SUM(in_amt), SUM(out_cnt), SUM(out_amt) "
            "FROM ("
            "  SELECT source_account_id AS counterparty_id, currency, 1 AS in_cnt, amount_minor AS in_amt, 0 AS out_cnt, 0 AS out_amt "
            "  FROM transactions WHERE dataset_id = ? AND timestamp <= ? AND destination_account_id = ? AND source_account_id != ? "
            "  UNION ALL "
            "  SELECT destination_account_id AS counterparty_id, currency, 0 AS in_cnt, 0 AS in_amt, 1 AS out_cnt, amount_minor AS out_amt "
            "  FROM transactions WHERE dataset_id = ? AND timestamp <= ? AND source_account_id = ? AND destination_account_id != ?"
            ") "
            "GROUP BY counterparty_id, currency "
            + cursor_clause
            + "ORDER BY counterparty_id ASC, currency ASC LIMIT ?",
            (
                [dataset_id, cutoff, account_id, account_id, dataset_id, cutoff, account_id, account_id]
                + cursor_params
                + [limit + 1]
            ),
        ).fetchall()
        has_more = len(rows) > limit
        page = rows[:limit]
        items = [
            {
                "schema_version": "1.0.0",
                "dataset_id": dataset_id,
                "snapshot_id": snapshot_id,
                "account_id": account_id,
                "counterparty_id": str(r[0]),
                "currency": str(r[1]),
                "incoming_count": int(r[2] or 0),
                "incoming_amount_minor": int(r[3] or 0),
                "outgoing_count": int(r[4] or 0),
                "outgoing_amount_minor": int(r[5] or 0),
            }
            for r in page
        ]
        next_cursor = (
            base64.urlsafe_b64encode(
                json.dumps([str(page[-1][0]), str(page[-1][1])], separators=(",", ":")).encode("utf-8")
            )
            .decode("ascii")
            .rstrip("=")
            if has_more and page
            else None
        )
        return items, next_cursor
