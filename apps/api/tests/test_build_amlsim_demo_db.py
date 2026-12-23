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

from scripts.build_amlsim_demo_db import (
    _check_artifacts,
    aggregate_afce_outputs,
    build_demo_db,
    derive_snapshot_as_of,
    enriched_checkpoint_if_needed,
    materialize_live_case_records,
)
from stratum_api.database import apply_migrations, connect
from stratum_api.database.repositories.read_queries import ReadQueryRepository
from stratum_worker.pipeline.amlsim_loader import AMLSimDatasetLoader
from stratum_worker.pipeline.errors import MissingDatasetError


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

    def test_derive_snapshot_as_of(self) -> None:
        self.assertEqual(derive_snapshot_as_of("amlsim-24k-2017-02-11"), "2017-02-11T00:00:00Z")
        with self.assertRaises(ValueError):
            derive_snapshot_as_of("amlsim-24k-2017-02-30")
        with self.assertRaises(ValueError):
            derive_snapshot_as_of("amlsim-24k-no-date")

    def test_loader_timestamp_precedence_and_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            ver = root / "v1"
            ver.mkdir()
            (ver / "accounts.jsonl").write_text("", encoding="utf-8")
            (ver / "transactions.jsonl").write_text("", encoding="utf-8")
            loader = AMLSimDatasetLoader(benchmarks_root=root)

            # last_transfer_day fallback
            (ver / "manifest.json").write_text(
                json.dumps({"last_transfer_day": "2017-04-01T00:00:00Z"}), encoding="utf-8"
            )
            snap = loader.load(dataset_id="ds", dataset_version="v1", snapshot_id="s1")
            self.assertEqual(snap.as_of, "2017-04-01T00:00:00Z")

            # explicit as_of overrides manifest
            snap = loader.load(
                dataset_id="ds",
                dataset_version="v1",
                snapshot_id="s1",
                as_of="2017-02-11T00:00:00Z",
            )
            self.assertEqual(snap.as_of, "2017-02-11T00:00:00Z")

            # observation_end overrides last_transfer_day
            (ver / "manifest.json").write_text(
                json.dumps(
                    {
                        "observation_end": "2017-03-15T00:00:00Z",
                        "last_transfer_day": "2017-04-01T00:00:00Z",
                    }
                ),
                encoding="utf-8",
            )
            snap = loader.load(dataset_id="ds", dataset_version="v1", snapshot_id="s1")
            self.assertEqual(snap.as_of, "2017-03-15T00:00:00Z")

            # missing timestamp (and ignoring observation_end_exclusive) raises clearly
            (ver / "manifest.json").write_text(
                json.dumps({"observation_end_exclusive": "2017-04-02T00:00:00Z"}),
                encoding="utf-8",
            )
            with self.assertRaises(MissingDatasetError):
                loader.load(dataset_id="ds", dataset_version="v1", snapshot_id="s1")

    def test_enriched_checkpoint_preserves_weights_and_original(self) -> None:
        import torch

        with tempfile.TemporaryDirectory() as tmp:
            orig_path = pathlib.Path(tmp) / "exp.pt"
            orig_weight = torch.tensor([1.0, 2.0, 3.0])
            torch.save(
                {
                    "model_version": "exp-v1",
                    "config": {"hidden_channels": 16},
                    "state_dict": {"w": orig_weight},
                },
                orig_path,
            )
            meta = {
                "dataset_id": "amlsim-24k",
                "currency": "USD",
                "feature_version": "account-features-v1",
                "training_label_cutoff": "2017-02-06T00:00:00Z",
            }
            with enriched_checkpoint_if_needed(orig_path, metadata=meta) as tmp_ckpt:
                self.assertNotEqual(tmp_ckpt, orig_path)
                loaded = torch.load(tmp_ckpt, map_location="cpu", weights_only=True)
                for k, v in meta.items():
                    self.assertEqual(loaded[k], v)
                self.assertTrue(torch.equal(loaded["state_dict"]["w"], orig_weight))

            # Temp copy cleaned up and original untouched.
            self.assertFalse(tmp_ckpt.exists())
            reloaded_orig = torch.load(orig_path, map_location="cpu", weights_only=True)
            self.assertNotIn("dataset_id", reloaded_orig)

    def test_risk_scores_persistence_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            conn = self._make_conn(pathlib.Path(tmp) / "scores.db")
            try:
                rows = [
                    {
                        "schema_version": "1.0.0",
                        "score_id": "score-abc123",
                        "account_id": "ACCT-10",
                        "model_version": "exp2-pw161_8-ep80-fg0",
                        "score": 0.9125,
                        "as_of": "2017-02-11T00:00:00Z",
                    }
                ]
                s1 = materialize_live_case_records(
                    conn,
                    dataset_id="TEST-DS-1",
                    snapshot_id="TEST-SNAP-1",
                    run_id="TEST-RUN-1",
                    currency="USD",
                    as_of="2017-02-11T00:00:00Z",
                    case_id="TEST-CASE-SCORES",
                    ring_ids=[],
                    evidence_ids=[],
                    risk_scores=rows,
                    model_version="exp2-pw161_8-ep80-fg0",
                )
                materialize_live_case_records(
                    conn,
                    dataset_id="TEST-DS-1",
                    snapshot_id="TEST-SNAP-1",
                    run_id="TEST-RUN-1",
                    currency="USD",
                    as_of="2017-02-11T00:00:00Z",
                    case_id="TEST-CASE-SCORES",
                    ring_ids=[],
                    evidence_ids=[],
                    risk_scores=rows,
                    model_version="exp2-pw161_8-ep80-fg0",
                )
                self.assertEqual(s1["risk_score_count"], 1)
                db_rows = conn.execute(
                    "SELECT score_id, account_id, model_version, score, as_of FROM risk_scores"
                ).fetchall()
                self.assertEqual(len(db_rows), 1)
                self.assertEqual(
                    tuple(db_rows[0]),
                    ("score-abc123", "ACCT-10", "exp2-pw161_8-ep80-fg0", 0.9125, "2017-02-11T00:00:00Z"),
                )
            finally:
                conn.close()

    def test_aggregate_afce_outputs_deduplicates_and_sums_metrics(self) -> None:
        from stratum_worker.pipeline.adapters import AFCEOutput

        o1 = AFCEOutput(
            run_id="r1",
            dataset_id="ds1",
            snapshot_id="s1",
            currency="USD",
            result={"run_id": "r1", "allocation_ids": ["a1"], "evidence_ids": ["e1"], "budget_exhausted": False},
            metrics={"explored": 3, "pruned": 1, "elapsed_ms": 5, "run_id": "r1"},
            afce_evidence=({"evidence_id": "e1", "transaction_ids": ["tx1"]},),
            identifier_associations=(),
            lineage_ring_ids={"s1": "ring-1"},
        )
        o2 = AFCEOutput(
            run_id="r1",
            dataset_id="ds1",
            snapshot_id="s1",
            currency="USD",
            result={"run_id": "r1", "allocation_ids": ["a1", "a2"], "evidence_ids": ["e1", "e2"], "budget_exhausted": True},
            metrics={"explored": 4, "pruned": 2, "elapsed_ms": 7, "run_id": "r1"},
            afce_evidence=(
                {"evidence_id": "e1", "transaction_ids": ["tx1"]},
                {"evidence_id": "e2", "transaction_ids": ["tx2"]},
            ),
            identifier_associations=(),
            lineage_ring_ids={"s1": "ring-1", "s2": "ring-2"},
        )
        merged = aggregate_afce_outputs([o1, o2])
        self.assertEqual(merged.result["allocation_ids"], ["a1", "a2"])
        self.assertEqual(merged.result["evidence_ids"], ["e1", "e2"])
        self.assertTrue(merged.result["budget_exhausted"])
        self.assertEqual(merged.metrics["explored"], 7)
        self.assertEqual(merged.metrics["pruned"], 3)
        self.assertEqual(merged.metrics["elapsed_ms"], 12)
        self.assertEqual(len(merged.afce_evidence), 2)
        self.assertEqual(merged.lineage_ring_ids, {"s1": "ring-1", "s2": "ring-2"})

    def test_aggregate_afce_outputs_preserves_zero_evidence(self) -> None:
        from stratum_worker.pipeline.adapters import AFCEOutput

        o1 = AFCEOutput(
            run_id="r1",
            dataset_id="ds1",
            snapshot_id="s1",
            currency="USD",
            result={"run_id": "r1", "allocation_ids": [], "evidence_ids": [], "budget_exhausted": False},
            metrics={"explored": 1, "pruned": 0, "elapsed_ms": 0, "run_id": "r1"},
            afce_evidence=(),
            identifier_associations=(),
            lineage_ring_ids={},
        )
        merged = aggregate_afce_outputs([o1])
        self.assertEqual(merged.result["evidence_ids"], [])
        self.assertEqual(merged.afce_evidence, ())
        self.assertEqual(merged.lineage_ring_ids, {})


if __name__ == "__main__":
    unittest.main()
