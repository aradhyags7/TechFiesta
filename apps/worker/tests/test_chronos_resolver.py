"""Focused tests for the snapshot-scoped Chronos historical evidence resolver."""

from __future__ import annotations

import pathlib
import sqlite3
import tempfile
import unittest

from stratum_api.database.connection import apply_migrations, connect
from stratum_worker.pipeline.chronos_resolver import (
    resolve_chronos_history,
    resolve_or_record_detected_at,
)


def _seed_day(
    conn: sqlite3.Connection,
    *,
    dataset_id: str,
    day: int,
    ring_id: str = "ring-1",
    with_worker_result: bool = True,
    completed_at: str | None = None,
) -> tuple[str, str]:
    snap_id = f"snap-d{day:02d}"
    run_id = f"run-d{day:02d}"
    as_of = f"2026-01-{day:02d}T00:00:00Z"
    created_at = completed_at or f"2026-01-{day:02d}T01:00:00Z"
    with conn:
        conn.execute("INSERT OR IGNORE INTO datasets (dataset_id, created_at) VALUES (?, '2026-01-01T00:00:00Z')", (dataset_id,))
        conn.execute(
            "INSERT INTO snapshots (dataset_id, snapshot_id, as_of, currency) VALUES (?, ?, ?, 'USD')",
            (dataset_id, snap_id, as_of),
        )
        conn.execute(
            "INSERT INTO investigation_runs (run_id, dataset_id, snapshot_id, currency, status, created_at) "
            "VALUES (?, ?, ?, 'USD', 'completed', ?)",
            (run_id, dataset_id, snap_id, as_of),
        )
        conn.execute(
            "INSERT INTO candidate_rings (dataset_id, snapshot_id, run_id, currency, ring_id, account_ids_json, score) "
            "VALUES (?, ?, ?, 'USD', ?, '[\"A\",\"B\"]', 0.9)",
            (dataset_id, snap_id, run_id, ring_id),
        )
        conn.execute(
            "INSERT INTO transactions (dataset_id, snapshot_id, transaction_id, source_account_id, "
            "destination_account_id, amount_minor, currency, timestamp, channel, schema_version) "
            "VALUES (?, ?, ?, 'A', 'B', 1000, 'USD', ?, 'sim', '1.0.0')",
            (dataset_id, snap_id, f"{snap_id}-tx-1", as_of),
        )
        if with_worker_result:
            conn.execute(
                "INSERT INTO worker_jobs (job_id, request_json, payload_sha256, state, created_at, updated_at) "
                "VALUES (?, '{}', 'ABC', 'succeeded', ?, ?)",
                (run_id, as_of, created_at),
            )
            conn.execute(
                "INSERT INTO worker_results (result_ref, job_id, run_id, dataset_id, dataset_version, snapshot_id, result_json, created_at) "
                "VALUES (?, ?, ?, ?, 'v1', ?, '{}', ?)",
                (f"sqlite://runs/{run_id}", run_id, run_id, dataset_id, snap_id, created_at),
            )
    return snap_id, run_id


class ChronosResolverTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.conn = connect(str(pathlib.Path(self._tmp.name) / "chronos.db"))
        apply_migrations(self.conn)

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_six_consecutive_usable_observations_and_five_insufficient(self) -> None:
        refs = []
        for day in range(1, 7):
            s, r = _seed_day(self.conn, dataset_id="ds-1", day=day)
            refs.append({"snapshot_id": s, "source_run_id": r})

        hist6 = resolve_chronos_history(
            self.conn,
            dataset_id="ds-1",
            chronos_history={"anchor": {"snapshot_id": "snap-d06", "ring_id": "ring-1"}, "snapshots": refs},
        )
        self.assertTrue(hist6.has_six_consecutive_usable)
        self.assertEqual(hist6.available_at_by_snapshot["snap-d06"], "2026-01-06T01:00:00Z")
        self.assertEqual(hist6.evidence_ready_at, "2026-01-06T01:00:00Z")
        # Strictly snapshot-scoped transactions
        self.assertEqual([t["transaction_id"] for t in hist6.observations[0].transactions], ["snap-d01-tx-1"])

        hist5 = resolve_chronos_history(
            self.conn,
            dataset_id="ds-1",
            chronos_history={"anchor": {"snapshot_id": "snap-d05", "ring_id": "ring-1"}, "snapshots": refs[:5]},
        )
        self.assertFalse(hist5.has_six_consecutive_usable)

    def test_missing_availability_resets_consecutive_series(self) -> None:
        refs = []
        for day in range(1, 8):
            s, r = _seed_day(self.conn, dataset_id="ds-1", day=day, with_worker_result=(day != 4))
            refs.append({"snapshot_id": s, "source_run_id": r})
        hist = resolve_chronos_history(
            self.conn,
            dataset_id="ds-1",
            chronos_history={"anchor": {"snapshot_id": "snap-d07", "ring_id": "ring-1"}, "snapshots": refs},
        )
        self.assertFalse(hist.has_six_consecutive_usable)
        self.assertEqual([len(run) for run in hist.consecutive_usable_runs], [3, 3])
        self.assertNotIn("snap-d04", hist.available_at_by_snapshot)

    def test_source_run_mismatch_rejected_and_detected_at_preserved_on_retry(self) -> None:
        _seed_day(self.conn, dataset_id="ds-1", day=1)
        _seed_day(self.conn, dataset_id="ds-2", day=2)
        with self.assertRaises(ValueError):
            resolve_chronos_history(
                self.conn,
                dataset_id="ds-1",
                chronos_history={
                    "anchor": {"snapshot_id": "snap-d01", "ring_id": "ring-1"},
                    "snapshots": [{"snapshot_id": "snap-d01", "source_run_id": "run-d02"}],
                },
            )
        with self.conn:
            self.conn.execute(
                "INSERT INTO emergence_records (dataset_id, snapshot_id, run_id, currency, ring_id, "
                "first_seen_at, estimated_at, detected_at, snapshot_ids_json, details_json) "
                "VALUES ('ds-1', 'snap-d01', 'run-d01', 'USD', 'ring-1', '2026-01-01T00:00:00Z', "
                "'2026-01-01T00:00:00Z', '2026-01-01T02:00:00Z', '[\"snap-d01\"]', '{}')"
            )
        det = resolve_or_record_detected_at(
            self.conn,
            dataset_id="ds-1",
            snapshot_id="snap-d01",
            ring_id="ring-1",
            evidence_ready_at="2026-01-01T01:00:00Z",
        )
        self.assertEqual(det, "2026-01-01T02:00:00Z")


if __name__ == "__main__":
    unittest.main()
