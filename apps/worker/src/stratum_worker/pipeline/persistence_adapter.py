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


def _allocation_capacities(
    snapshot: LoadedSnapshot, run_id: str, allocations: tuple[dict[str, Any], ...]
) -> dict[str, int]:
    """Resolve observed amounts from this batch and check total attributed flow."""
    if not allocations:
        return {}

    attributed: dict[str, int] = {}
    for alloc in allocations:
        if alloc["run_id"] != run_id or alloc["currency"] != snapshot.currency:
            raise ValueError("Allocation run or currency mismatch")
        amount = alloc["amount_minor"]
        if type(amount) is not int or amount < 0:
            raise ValueError("Invalid allocation amount")
        tx_id = alloc["transaction_id"]
        attributed[tx_id] = attributed.get(tx_id, 0) + amount

    observed: dict[str, int] = {}
    for tx in snapshot.payload.get("batch", ()):
        if not isinstance(tx, dict) or tx.get("transaction_id") not in attributed:
            continue
        tx_id = tx["transaction_id"]
        if (tx.get("dataset_id", snapshot.dataset_id) != snapshot.dataset_id
                or tx.get("currency", snapshot.currency) != snapshot.currency):
            raise ValueError("Allocation transaction outside snapshot dataset or currency")
        if tx_id in observed:
            raise ValueError("Ambiguous allocation transaction in snapshot")
        capacity = tx["amount_minor"]
        if type(capacity) is not int or attributed[tx_id] > capacity:
            raise ValueError("Invalid or exceeded allocation capacity")
        observed[tx_id] = capacity
    if len(observed) != len(attributed):
        raise ValueError("Allocation transaction missing from snapshot")
    return observed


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
            batch = snapshot.payload.get("batch", ())
            observed = _allocation_capacities(snapshot, run_id, afce_output.allocations)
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

                for alloc in afce_output.allocations:
                    tx_id = alloc["transaction_id"]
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
                            cur,
                            alloc["allocation_id"],
                            tx_id,
                            observed[tx_id],
                            alloc["amount_minor"],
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

                for reason_row in getattr(intelligence_output, "bystander_reasons", ()) or ():
                    if not isinstance(reason_row, dict) or not reason_row.get("account_id"):
                        continue
                    self._conn.execute(
                        """
                        INSERT OR REPLACE INTO bystander_reasons
                            (dataset_id, snapshot_id, run_id, currency, account_id,
                             outlook, reasons_json, uncertainties_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            ds,
                            snap,
                            run_id,
                            str(reason_row.get("currency") or cur),
                            str(reason_row["account_id"]),
                            reason_row.get("outlook"),
                            _dumps(reason_row.get("reasons", [])),
                            _dumps(reason_row.get("uncertainties", [])),
                        ),
                    )

                for op in getattr(intelligence_output, "operations", ()) or ():
                    if not isinstance(op, dict) or not op.get("operation_id"):
                        continue
                    self._conn.execute(
                        """
                        INSERT OR REPLACE INTO operations
                            (dataset_id, snapshot_id, run_id, currency,
                             operation_id, ring_ids_json, evidence_ids_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            ds,
                            snap,
                            run_id,
                            cur,
                            str(op["operation_id"]),
                            _dumps(op.get("ring_ids", [])),
                            _dumps(op.get("evidence_ids", [])),
                        ),
                    )

                for link in getattr(intelligence_output, "network_links", ()) or ():
                    if not isinstance(link, dict) or not link.get("link_id"):
                        continue
                    self._conn.execute(
                        """
                        INSERT OR REPLACE INTO network_links
                            (link_id, dataset_id, snapshot_id, run_id, currency,
                             source_ring_id, target_ring_id, kind, evidence_ids_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            str(link["link_id"]),
                            ds,
                            snap,
                            run_id,
                            cur,
                            str(link["source_ring_id"]),
                            str(link["target_ring_id"]),
                            str(link["kind"]),
                            _dumps(link.get("evidence_ids", [])),
                        ),
                    )

                for fp in getattr(intelligence_output, "fingerprints", ()) or ():
                    if not isinstance(fp, dict) or not fp.get("ring_id"):
                        continue
                    self._conn.execute(
                        """
                        INSERT OR REPLACE INTO fingerprints
                            (dataset_id, snapshot_id, run_id, currency, ring_id,
                             descriptor_version, vector_json, descriptors_json,
                             budget_exhausted, as_of)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            ds,
                            snap,
                            run_id,
                            str(fp.get("currency") or cur),
                            str(fp["ring_id"]),
                            str(fp["descriptor_version"]),
                            _dumps(fp.get("vector", [])),
                            _dumps(fp.get("descriptors", [])),
                            1 if fp.get("budget_exhausted", False) else 0,
                            str(fp.get("as_of") or as_of),
                        ),
                    )

                for em in getattr(intelligence_output, "emergence_records", ()) or ():
                    if not isinstance(em, dict) or not em.get("ring_id"):
                        continue
                    est_at = em.get("estimated_at")
                    det_at = em.get("detected_at")
                    if not isinstance(est_at, str) or not est_at or not isinstance(det_at, str) or not det_at:
                        continue
                    self._conn.execute(
                        """
                        INSERT OR REPLACE INTO emergence_records
                            (dataset_id, snapshot_id, run_id, currency, ring_id,
                             first_seen_at, estimated_at, detected_at,
                             snapshot_ids_json, details_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            ds,
                            snap,
                            run_id,
                            cur,
                            str(em["ring_id"]),
                            str(em.get("first_seen_at") or est_at),
                            est_at,
                            det_at,
                            _dumps(em.get("snapshot_ids", [])),
                            _dumps(em.get("details", {})),
                        ),
                    )

                inserted_txs: list[dict[str, Any]] = []
                for tx in batch:
                    if not isinstance(tx, dict) or not tx.get("transaction_id"):
                        continue
                    tx_row = {
                        "schema_version": str(tx.get("schema_version") or "1.0.0"),
                        "dataset_id": str(tx.get("dataset_id") or ds),
                        "transaction_id": str(tx["transaction_id"]),
                        "source_account_id": str(tx["source_account_id"]),
                        "destination_account_id": str(tx["destination_account_id"]),
                        "amount_minor": int(tx["amount_minor"]),
                        "currency": str(tx.get("currency") or cur),
                        "timestamp": str(tx["timestamp"]),
                        "channel": str(tx.get("channel") or "sim"),
                    }
                    self._conn.execute(
                        """
                        INSERT OR IGNORE INTO transactions
                            (dataset_id, snapshot_id, transaction_id, source_account_id, destination_account_id,
                             amount_minor, currency, timestamp, channel, schema_version)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            tx_row["dataset_id"],
                            snap,
                            tx_row["transaction_id"],
                            tx_row["source_account_id"],
                            tx_row["destination_account_id"],
                            tx_row["amount_minor"],
                            tx_row["currency"],
                            tx_row["timestamp"],
                            tx_row["channel"],
                            tx_row["schema_version"],
                        ),
                    )
                    inserted_txs.append(tx_row)

                ring_ids: list[str] = []
                for cand in getattr(ml_output, "candidates", ()) or ():
                    ring = getattr(cand, "ring", cand)
                    if isinstance(ring, dict):
                        rid = ring.get("ring_id")
                        acct_ids = list(ring.get("account_ids", ()))
                        rscore = ring.get("score")
                    else:
                        rid = getattr(ring, "ring_id", None)
                        acct_ids = list(getattr(ring, "account_ids", ()))
                        rscore = getattr(ring, "score", None)
                    if not isinstance(rid, str) or not rid or not isinstance(rscore, (int, float)):
                        continue
                    self._conn.execute(
                        """
                        INSERT OR IGNORE INTO candidate_rings
                            (dataset_id, snapshot_id, run_id, currency, ring_id, account_ids_json, score)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (ds, snap, run_id, cur, rid, _dumps(acct_ids), float(rscore)),
                    )
                    if rid not in ring_ids:
                        ring_ids.append(rid)

                for rid in afce_output.lineage_ring_ids.values():
                    if isinstance(rid, str) and rid and rid not in ring_ids:
                        ring_ids.append(rid)

                model_version = str(getattr(ml_output, "model_version", None) or "unknown")
                for row in getattr(ml_output, "risk_scores", ()) or ():
                    if not isinstance(row, dict):
                        continue
                    acct_id = row.get("account_id")
                    score_val = row.get("score")
                    if not isinstance(acct_id, str) or not acct_id or not isinstance(score_val, (int, float)):
                        continue
                    score_id = str(row.get("score_id") or f"{run_id}:{acct_id}")
                    self._conn.execute(
                        """
                        INSERT OR REPLACE INTO risk_scores
                            (score_id, dataset_id, snapshot_id, run_id, currency,
                             account_id, model_version, score, as_of)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            score_id,
                            ds,
                            snap,
                            run_id,
                            cur,
                            acct_id,
                            str(row.get("model_version") or model_version),
                            float(score_val),
                            str(row.get("as_of") or as_of),
                        ),
                    )

                evidence_ids = list(dict.fromkeys(e for e in res.get("evidence_ids", []) if isinstance(e, str) and e))
                self._conn.execute(
                    """
                    UPDATE cases
                    SET ring_ids_json = ?, evidence_ids_json = ?
                    WHERE current_run_id = ?
                    """,
                    (_dumps(ring_ids), _dumps(evidence_ids), run_id),
                )

                if inserted_txs:
                    gen_row = self._conn.execute(
                        "SELECT generation FROM event_generations WHERE run_id = ? LIMIT 1",
                        (run_id,),
                    ).fetchone()
                    if gen_row is None:
                        next_gen = int(
                            self._conn.execute(
                                "SELECT COALESCE(MAX(generation), 0) + 1 FROM event_generations"
                            ).fetchone()[0]
                        )
                        self._conn.execute(
                            "INSERT INTO event_generations (generation, run_id, created_at) VALUES (?, ?, ?)",
                            (next_gen, run_id, as_of),
                        )
                        generation = next_gen
                    else:
                        generation = int(gen_row[0])

                    for tx_row in inserted_txs:
                        event_id = f"evt-{run_id}-{tx_row['transaction_id']}"
                        self._conn.execute(
                            """
                            INSERT OR IGNORE INTO event_log
                                (event_id, schema_version, event_type, generation, subject,
                                 occurred_at, run_id, payload_json)
                            VALUES (?, '1.0.0', 'transactions.ingested', ?, 'transactions.ingested', ?, ?, ?)
                            """,
                            (
                                event_id,
                                generation,
                                tx_row["timestamp"],
                                run_id,
                                _dumps(tx_row),
                            ),
                        )
        except Exception as exc:
            raise PersistenceError(f"Failed to persist run '{run_id}': {exc}") from exc

        return (f"sqlite://runs/{run_id}",)
