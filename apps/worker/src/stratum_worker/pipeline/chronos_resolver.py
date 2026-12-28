"""Read-only snapshot-scoped historical evidence resolver for Chronos H-011.

Resolves references-only ``chronos_history`` entries exclusively from persisted
SQLite records:
- ``snapshots`` for authoritative ``as_of`` and ``currency``.
- ``transactions`` strictly scoped by ``(dataset_id, snapshot_id, timestamp <= as_of)``.
- ``candidate_rings`` scoped by ``(dataset_id, snapshot_id, run_id)``.
- ``worker_results.created_at`` as the sole authoritative ``available_at``.

Never falls back to ``snapshots.as_of``, ``investigation_runs.created_at``,
``worker_jobs.created_at``, or current wall-clock time for ``available_at``.
Never reads GroundTruth.
"""

from __future__ import annotations

from dataclasses import dataclass
import datetime as dt
import json
import sqlite3
from typing import Any, Mapping


_SECONDS_PER_DAY = 86400
_MIN_CONSECUTIVE_USABLE = 6


def _parse_utc(ts: str) -> dt.datetime:
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class ResolvedObservation:
    snapshot_id: str
    as_of: str
    currency: str
    source_run_id: str | None
    available_at: str | None
    transactions: tuple[dict[str, Any], ...]
    candidate_rings: tuple[dict[str, Any], ...]

    @property
    def usable(self) -> bool:
        return self.available_at is not None


@dataclass(frozen=True)
class ResolvedChronosHistory:
    dataset_id: str
    anchor_snapshot_id: str
    anchor_ring_id: str
    observations: tuple[ResolvedObservation, ...]
    consecutive_usable_runs: tuple[tuple[ResolvedObservation, ...], ...]
    available_at_by_snapshot: dict[str, str]
    evidence_ready_at: str | None

    @property
    def has_six_consecutive_usable(self) -> bool:
        return any(len(seq) >= _MIN_CONSECUTIVE_USABLE for seq in self.consecutive_usable_runs)


def resolve_chronos_history(
    conn: sqlite3.Connection,
    *,
    dataset_id: str,
    chronos_history: Mapping[str, Any],
) -> ResolvedChronosHistory:
    """Resolve references-only ``chronos_history`` from persisted SQLite rows."""
    anchor = chronos_history["anchor"]
    anchor_snapshot_id = str(anchor["snapshot_id"])
    anchor_ring_id = str(anchor["ring_id"])

    observations: list[ResolvedObservation] = []
    available_map: dict[str, str] = {}

    for ref in chronos_history["snapshots"]:
        snapshot_id = str(ref["snapshot_id"])
        source_run_id = ref.get("source_run_id")
        if source_run_id is not None:
            source_run_id = str(source_run_id)
            run_row = conn.execute(
                "SELECT 1 FROM investigation_runs "
                "WHERE run_id = ? AND dataset_id = ? AND snapshot_id = ? LIMIT 1",
                (source_run_id, dataset_id, snapshot_id),
            ).fetchone()
            if run_row is None:
                raise ValueError(
                    f"source_run_id '{source_run_id}' does not belong to "
                    f"dataset '{dataset_id}' and snapshot '{snapshot_id}'"
                )

        snap_row = conn.execute(
            "SELECT as_of, currency FROM snapshots "
            "WHERE dataset_id = ? AND snapshot_id = ? LIMIT 1",
            (dataset_id, snapshot_id),
        ).fetchone()
        if snap_row is None:
            raise ValueError(f"Snapshot '{snapshot_id}' not found in dataset '{dataset_id}'")
        as_of = str(snap_row[0])
        currency = str(snap_row[1])

        # Strictly snapshot-scoped transaction read (excludes legacy snapshot_id IS NULL rows).
        tx_rows = conn.execute(
            "SELECT dataset_id, snapshot_id, transaction_id, source_account_id, "
            "destination_account_id, amount_minor, currency, timestamp, channel "
            "FROM transactions "
            "WHERE dataset_id = ? AND snapshot_id = ? AND timestamp <= ? "
            "ORDER BY timestamp ASC, transaction_id ASC",
            (dataset_id, snapshot_id, as_of),
        ).fetchall()
        txs = tuple(
            {
                "dataset_id": r[0],
                "snapshot_id": r[1],
                "transaction_id": r[2],
                "source_account_id": r[3],
                "destination_account_id": r[4],
                "amount_minor": int(r[5]),
                "currency": r[6],
                "timestamp": r[7],
                **({"channel": r[8]} if r[8] is not None else {}),
            }
            for r in tx_rows
        )

        # Candidate rings scoped to (dataset_id, snapshot_id[, run_id]).
        if source_run_id is not None:
            ring_rows = conn.execute(
                "SELECT ring_id, run_id, account_ids_json, score FROM candidate_rings "
                "WHERE dataset_id = ? AND snapshot_id = ? AND run_id = ? "
                "ORDER BY ring_id ASC",
                (dataset_id, snapshot_id, source_run_id),
            ).fetchall()
            run_ids_used = [source_run_id]
        else:
            ring_rows = conn.execute(
                "SELECT ring_id, run_id, account_ids_json, score FROM candidate_rings "
                "WHERE dataset_id = ? AND snapshot_id = ? "
                "ORDER BY ring_id ASC, run_id ASC",
                (dataset_id, snapshot_id),
            ).fetchall()
            run_ids_used = sorted({str(r[1]) for r in ring_rows})

        rings = tuple(
            {
                "ring_id": str(r[0]),
                "run_id": str(r[1]),
                "account_ids": json.loads(r[2]),
                "score": float(r[3]),
            }
            for r in ring_rows
        )

        # Authoritative available_at comes ONLY from worker_results.created_at.
        avail_times: list[str] = []
        for rid in run_ids_used:
            res_row = conn.execute(
                "SELECT wr.created_at FROM worker_results wr "
                "JOIN worker_jobs wj ON wj.job_id = wr.job_id "
                "WHERE wr.run_id = ? AND wr.dataset_id = ? AND wr.snapshot_id = ? "
                "  AND wj.state = 'succeeded' "
                "ORDER BY wr.created_at DESC LIMIT 1",
                (rid, dataset_id, snapshot_id),
            ).fetchone()
            if res_row and res_row[0]:
                avail_times.append(str(res_row[0]))

        available_at: str | None = None
        if run_ids_used and len(avail_times) == len(run_ids_used):
            available_at = max(avail_times, key=_parse_utc)
            available_map[snapshot_id] = available_at

        observations.append(
            ResolvedObservation(
                snapshot_id=snapshot_id,
                as_of=as_of,
                currency=currency,
                source_run_id=source_run_id,
                available_at=available_at,
                transactions=txs,
                candidate_rings=rings,
            )
        )

    # Order oldest-first strictly by persisted snapshots.as_of.
    observations.sort(key=lambda obs: _parse_utc(obs.as_of))

    # Build consecutive usable daily runs; missing/unverifiable observations or gaps reset.
    runs: list[list[ResolvedObservation]] = []
    current: list[ResolvedObservation] = []
    for obs in observations:
        if not obs.usable:
            if current:
                runs.append(current)
                current = []
            continue
        if current:
            delta = (_parse_utc(obs.as_of) - _parse_utc(current[-1].as_of)).total_seconds()
            if delta != _SECONDS_PER_DAY:
                runs.append(current)
                current = []
        current.append(obs)
    if current:
        runs.append(current)

    evidence_ready_at: str | None = None
    if available_map:
        evidence_ready_at = max(available_map.values(), key=_parse_utc)

    return ResolvedChronosHistory(
        dataset_id=dataset_id,
        anchor_snapshot_id=anchor_snapshot_id,
        anchor_ring_id=anchor_ring_id,
        observations=tuple(observations),
        consecutive_usable_runs=tuple(tuple(seq) for seq in runs),
        available_at_by_snapshot=available_map,
        evidence_ready_at=evidence_ready_at,
    )


def resolve_or_record_detected_at(
    conn: sqlite3.Connection,
    *,
    dataset_id: str,
    snapshot_id: str,
    ring_id: str,
    evidence_ready_at: str,
) -> str:
    """Return existing persisted ``detected_at`` on retry, else current UTC (>= evidence_ready_at)."""
    row = conn.execute(
        "SELECT detected_at FROM emergence_records "
        "WHERE dataset_id = ? AND snapshot_id = ? AND ring_id = ? "
        "  AND detected_at IS NOT NULL "
        "LIMIT 1",
        (dataset_id, snapshot_id, ring_id),
    ).fetchone()
    if row and row[0]:
        return str(row[0])
    now = _utc_now()
    if _parse_utc(now) < _parse_utc(evidence_ready_at):
        return evidence_ready_at
    return now


def execute_chronos_history(
    conn: sqlite3.Connection,
    *,
    dataset_id: str,
    chronos_history: Mapping[str, Any],
) -> tuple[dict[str, Any], ...]:
    """Resolve and run real Chronos multi-snapshot emergence detection.

    Returns an empty tuple whenever history has fewer than 6 consecutive usable
    daily observations or Chronos detects no confirmed emergence. Never invents
    metrics, ChangePoint objects, or timestamps.
    """
    resolved = resolve_chronos_history(
        conn, dataset_id=dataset_id, chronos_history=chronos_history
    )
    if not resolved.has_six_consecutive_usable or resolved.evidence_ready_at is None:
        return ()

    # Pick the longest consecutive usable daily sequence containing >= 6 observations.
    usable_seq = max(
        (seq for seq in resolved.consecutive_usable_runs if len(seq) >= _MIN_CONSECUTIVE_USABLE),
        key=len,
        default=(),
    )
    if not usable_seq:
        return ()

    from stratum_intelligence.chronos.lineage import CommunityRef
    from stratum_intelligence.chronos.snapshots import prepare_snapshots
    from stratum_intelligence.chronos.timeline import RecordedDetection, run_chronos

    snapshot_records = []
    tx_records = []
    ring_records = []
    for obs in usable_seq:
        graph_id = f"graph-{dataset_id}-{obs.snapshot_id}"
        snapshot_records.append(
            {
                "schema_version": "1.0.0",
                "snapshot_id": obs.snapshot_id,
                "graph_id": graph_id,
                "as_of": obs.as_of,
            }
        )
        for tx in obs.transactions:
            tx_item: dict[str, Any] = {
                "schema_version": "1.0.0",
                "transaction_id": tx["transaction_id"],
                "dataset_id": tx["dataset_id"],
                "source_account_id": tx["source_account_id"],
                "destination_account_id": tx["destination_account_id"],
                "amount_minor": int(tx["amount_minor"]),
                "currency": tx["currency"],
                "timestamp": tx["timestamp"],
            }
            if tx.get("channel") is not None:
                tx_item["channel"] = tx["channel"]
            tx_records.append(tx_item)
        for ring in obs.candidate_rings:
            ring_records.append(
                {
                    "schema_version": "1.0.0",
                    "ring_id": ring["ring_id"],
                    "snapshot_id": obs.snapshot_id,
                    "account_ids": list(ring["account_ids"]),
                    "score": float(ring["score"]),
                }
            )

    anchor_ref = CommunityRef(resolved.anchor_snapshot_id, resolved.anchor_ring_id)
    if not any(
        r["snapshot_id"] == anchor_ref.snapshot_id and r["ring_id"] == anchor_ref.ring_id
        for r in ring_records
    ):
        return ()

    hist_snaps = prepare_snapshots(tx_records, snapshot_records)
    detected_at = resolve_or_record_detected_at(
        conn,
        dataset_id=dataset_id,
        snapshot_id=resolved.anchor_snapshot_id,
        ring_id=resolved.anchor_ring_id,
        evidence_ready_at=resolved.evidence_ready_at,
    )
    timeline = run_chronos(
        hist_snaps,
        ring_records,
        anchor=anchor_ref,
        available_at=resolved.available_at_by_snapshot,
    )
    out: list[dict[str, Any]] = []
    for rec in timeline.emergence_records():
        out.append(
            {
                "ring_id": rec["ring_id"],
                "first_seen_at": rec["estimated_at"],
                "estimated_at": rec["estimated_at"],
                "detected_at": rec["detected_at"],
                "snapshot_ids": [obs.snapshot_id for obs in usable_seq],
                "details": {
                    "anchor_snapshot_id": resolved.anchor_snapshot_id,
                    "observation_count": len(usable_seq),
                },
            }
        )
    if not out:
        for ch in getattr(timeline, "change_points", ()):
            est_at = ch.evidence.first_shift.as_of
            out.append(
                {
                    "ring_id": anchor_ref.ring_id,
                    "first_seen_at": est_at,
                    "estimated_at": est_at,
                    "detected_at": detected_at,
                    "snapshot_ids": [obs.snapshot_id for obs in usable_seq],
                    "details": {
                        "anchor_snapshot_id": resolved.anchor_snapshot_id,
                        "observation_count": len(usable_seq),
                        "metric": ch.evidence.metric,
                    },
                }
            )
    return tuple(out)
