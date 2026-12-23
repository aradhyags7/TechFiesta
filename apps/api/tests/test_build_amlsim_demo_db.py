"""Unit tests for scripts/build_amlsim_demo_db.py mapping logic (controlled fixtures only)."""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.build_amlsim_demo_db import _check_artifacts, build_demo_db, materialize_live_case_records
from stratum_api.database import apply_migrations, connect
from stratum_api.database.repositories.read_queries import ReadQueryRepository


class BuildAmlsimDemoDbTests(unittest.TestCase):
    def _make_conn(self, db_path: pathlib.Path):
        conn = connect(str(db_path))
        apply_migrations(conn)
        conn.execute(
            "INSERT INTO datasets (dataset_id, created_at) VALUES (?, ?)",
            ("TEST-DS-1", "2026-02-11T00:00:00Z"),
        )
        conn.execute(
            "INSERT INTO snapshots (dataset_id, snapshot_id, as_of, currency) VALUES (?, ?, ?, ?)",
            ("TEST-DS-1", "TEST-SNAP-1", "2026-02-11T23:59:59Z", "USD"),
        )
        conn.execute(
            """
            INSERT INTO investigation_runs
                (run_id, dataset_id, snapshot_id, currency, status, created_at)
            VALUES (?, ?, ?, ?, 'completed', ?)
            """,
            ("TEST-RUN-1", "TEST-DS-1", "TEST-SNAP-1", "USD", "2026-02-11T23:59:59Z"),
        )
        conn.commit()
        return conn

    def test_materialize_preserves_zero_evidence_honestly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "zero.db"
            conn = self._make_conn(db_path)
            try:
                summary = materialize_live_case_records(
                    conn,
                    dataset_id="TEST-DS-1",
                    snapshot_id="TEST-SNAP-1",
                    run_id="TEST-RUN-1",
                    currency="USD",
                    as_of="2026-02-11T23:59:59Z",
                    case_id="TEST-CASE-ZERO",
                    ring_ids=["TEST-RING-1"],
                    evidence_ids=[],
                    risk_scores=[{"account_id": "ACCT-1", "score": 0.42}],
                    model_version="test-model",
                )
                self.assertEqual(summary["evidence_count"], 0)
                self.assertEqual(summary["risk_score_count"], 1)

                row = conn.execute(
                    "SELECT evidence_ids_json FROM cases WHERE case_id = ?",
                    ("TEST-CASE-ZERO",),
                ).fetchone()
                self.assertEqual(json.loads(row[0]), [])

                report = ReadQueryRepository(conn).get_case_report("TEST-CASE-ZERO")
                self.assertIsNotNone(report)
                self.assertEqual(report["evidence_ids"], [])
                self.assertEqual(report["case_id"], "TEST-CASE-ZERO")
            finally:
                conn.close()

    def test_refuses_overwrite_without_force(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "existing.db"
            db_path.write_text("do-not-overwrite", encoding="utf-8")

            class Args:
                output = str(db_path)
                force = False
                benchmark_dir = None
                inputs_dir = None
                checkpoint = None
                cli_binary = None

            with self.assertRaises(FileExistsError):
                build_demo_db(Args())
            self.assertEqual(db_path.read_text(encoding="utf-8"), "do-not-overwrite")

    def test_check_artifacts_reports_missing_paths(self) -> None:
        missing = _check_artifacts(
            benchmark_dir=pathlib.Path("/nonexistent/bench"),
            inputs_dir=pathlib.Path("/nonexistent/inputs"),
            checkpoint=pathlib.Path("/nonexistent/model.pt"),
            cli_binary=pathlib.Path("/nonexistent/stratum-cli.exe"),
        )
        self.assertEqual(len(missing), 4)


if __name__ == "__main__":
    unittest.main()
