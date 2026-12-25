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

    def test_load_daily_window_policy_and_validation(self) -> None:
        from stratum_worker.pipeline.afce_input import load_daily_window_policy
        from stratum_worker.pipeline.errors import InvalidJobConfigError

        policy = load_daily_window_policy()
        self.assertEqual(policy, {"gap_seconds": 172800, "horizon_seconds": 172800, "depth": 2})

        with tempfile.TemporaryDirectory() as tmp:
            missing = pathlib.Path(tmp) / "missing.json"
            with self.assertRaises(InvalidJobConfigError):
                load_daily_window_policy(missing)

            bad = pathlib.Path(tmp) / "bad.json"
            bad.write_text(json.dumps({"gap_seconds": 0, "horizon_seconds": 172800, "depth": 2}), encoding="utf-8")
            with self.assertRaises(InvalidJobConfigError):
                load_daily_window_policy(bad)

    def test_materialize_candidate_ring_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            conn = self._make_conn(pathlib.Path(tmp) / "rings.db")
            try:
                cand = {
                    "schema_version": "1.0.0",
                    "snapshot_id": "TEST-SNAP-1",
                    "ring_id": "ring-idem-1",
                    "account_ids": ["A1", "A2"],
                    "score": 0.75,
                }
                for _ in range(2):
                    materialize_live_case_records(
                        conn,
                        dataset_id="TEST-DS-1",
                        snapshot_id="TEST-SNAP-1",
                        run_id="TEST-RUN-1",
                        currency="USD",
                        as_of="2017-02-11T00:00:00Z",
                        case_id="TEST-CASE-RINGS",
                        ring_ids=["ring-idem-1"],
                        evidence_ids=[],
                        risk_scores=[],
                        model_version="exp-v1",
                        candidate=cand,
                    )
                rows = conn.execute(
                    "SELECT ring_id, score, account_ids_json FROM candidate_rings"
                ).fetchall()
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0][0], "ring-idem-1")
                self.assertEqual(rows[0][1], 0.75)
                self.assertEqual(json.loads(rows[0][2]), ["A1", "A2"])
            finally:
                conn.close()

    def _run_build_demo_db_with_fakes(
        self,
        tmp: pathlib.Path,
        *,
        seed_transaction_id: str | None = None,
        afce_config_json: dict[str, object] | None = None,
        max_candidates: int = 10,
        fail_ring_ids_path_limit: set[str] | None = None,
    ) -> tuple[dict[str, object], list[tuple[dict[str, object], dict[str, object]]], pathlib.Path]:
        import argparse
        from dataclasses import dataclass
        from types import SimpleNamespace
        from unittest.mock import patch

        import torch
        from stratum_worker.pipeline.adapters import AFCEOutput, LoadedSnapshot
        from build_amlsim_demo_db import build_demo_db

        @dataclass(frozen=True)
        class FakeHints:
            seed_transaction_ids: tuple[str, ...]
            has_supported_seed: bool = True

        @dataclass(frozen=True)
        class FakeCand:
            ring: object
            hints: FakeHints

        @dataclass(frozen=True)
        class FakeMLOutput:
            candidates: tuple[FakeCand, ...]
            risk_scores: tuple = ()
            model_version: str = "exp-v1"

        bench = tmp / "amlsim-24k-v1"
        inputs = tmp / "amlsim-24k-inputs-v1"
        bench.mkdir()
        inputs.mkdir()
        (bench / "transactions.jsonl").write_text("", encoding="utf-8")

        ckpt = tmp / "exp.pt"
        torch.save(
            {
                "model_version": "exp-v1",
                "dataset_id": "amlsim-24k",
                "currency": "USD",
                "feature_version": "account-features-v1",
                "training_label_cutoff": "2017-02-06T00:00:00Z",
                "config": {"hidden_channels": 16},
                "state_dict": {},
            },
            ckpt,
        )
        cli = tmp / "stratum-cli.exe"
        cli.write_bytes(b"")
        out_db = tmp / "out.db"
        cfg_file = None
        if afce_config_json is not None:
            cfg_file = tmp / "afce.json"
            cfg_file.write_text(json.dumps(afce_config_json), encoding="utf-8")

        snapshot = LoadedSnapshot(
            dataset_id="amlsim-24k",
            dataset_version="amlsim-24k-v1",
            snapshot_id="amlsim-24k-2017-02-11",
            as_of="2017-02-11T00:00:00Z",
            currency="USD",
            payload={
                "batch": [
                    {
                        "transaction_id": "TX-EXPLICIT",
                        "source_account_id": "X0",
                        "destination_account_id": "B1",
                    }
                ]
            },
        )
        cand1 = FakeCand(
            ring=SimpleNamespace(
                snapshot_id="amlsim-24k-2017-02-11",
                ring_id="ring-primary",
                account_ids=("A1", "A2"),
                score=0.91,
            ),
            hints=FakeHints(seed_transaction_ids=("TX-1",), has_supported_seed=True),
        )
        cand2 = FakeCand(
            ring=SimpleNamespace(
                snapshot_id="amlsim-24k-2017-02-11",
                ring_id="ring-secondary",
                account_ids=("B1", "B2"),
                score=0.72,
            ),
            hints=FakeHints(seed_transaction_ids=("TX-2",), has_supported_seed=True),
        )
        ml_output = FakeMLOutput(
            candidates=(cand1, cand2),
            risk_scores=(),
            model_version="exp-v1",
        )
        observed_calls: list[tuple[dict[str, object], dict[str, object]]] = []

        class FakeLoader:
            def __init__(self, **_kwargs):
                pass

            def load(self, **_kwargs):
                return snapshot

        class FakeMLAdapter:
            @classmethod
            def from_checkpoint(cls, _path):
                return cls()

            def infer(self, _snapshot, *, run_id, max_forward_gap_seconds):
                self.last_gap = max_forward_gap_seconds
                return ml_output

        class FakeAFCEAdapter:
            def __init__(self, **_kwargs):
                pass

            def run(self, req, *, snapshot):
                observed_calls.append((dict(req), dict(snapshot.payload["afce_config"])))
                if fail_ring_ids_path_limit and req["ring_id"] in fail_ring_ids_path_limit:
                    from stratum_worker.pipeline.errors import AFCEExecutionError
                    raise AFCEExecutionError('AFCE CLI exited with code 1: {"error":"path_limit"}')
                return AFCEOutput(
                    run_id=req["run_id"],
                    dataset_id="amlsim-24k",
                    snapshot_id="amlsim-24k-2017-02-11",
                    currency="USD",
                    result={"run_id": req["run_id"], "allocation_ids": [], "evidence_ids": [], "budget_exhausted": False},
                    metrics={"explored": 1, "pruned": 0, "elapsed_ms": 0, "run_id": req["run_id"]},
                    afce_evidence=(),
                    identifier_associations=(),
                    lineage_ring_ids={},
                )

        class FakeIntelAdapter:
            def process(self, _afce_output, *, snapshot):
                return SimpleNamespace(roles=(), bystanders=(), operations=(), links=(), timelines=(), emergences=())

        class FakePersistence:
            def __init__(self, conn):
                self._conn = conn

            def persist_run(self, *, snapshot, run_id, **_kwargs):
                with self._conn:
                    self._conn.execute(
                        "INSERT OR IGNORE INTO datasets (dataset_id, created_at) VALUES (?, ?)",
                        (snapshot.dataset_id, snapshot.as_of),
                    )
                    self._conn.execute(
                        "INSERT OR IGNORE INTO snapshots (dataset_id, snapshot_id, as_of, currency) VALUES (?, ?, ?, ?)",
                        (snapshot.dataset_id, snapshot.snapshot_id, snapshot.as_of, snapshot.currency),
                    )
                    self._conn.execute(
                        "INSERT OR IGNORE INTO investigation_runs (run_id, dataset_id, snapshot_id, currency, status, created_at) VALUES (?, ?, ?, ?, 'completed', ?)",
                        (run_id, snapshot.dataset_id, snapshot.snapshot_id, snapshot.currency, snapshot.as_of),
                    )

        args = argparse.Namespace(
            output=str(out_db),
            dataset_id="amlsim-24k",
            dataset_version="amlsim-24k-v1",
            snapshot_id="amlsim-24k-2017-02-11",
            as_of=None,
            run_id="run-test-multi",
            case_id="case-test-multi",
            benchmark_dir=str(bench),
            inputs_dir=str(inputs),
            checkpoint=str(ckpt),
            cli_binary=str(cli),
            afce_config=str(cfg_file) if cfg_file else None,
            seed_transaction_id=seed_transaction_id,
            max_candidates=max_candidates,
            force=True,
        )
        with (
            patch("stratum_worker.pipeline.amlsim_loader.AMLSimDatasetLoader", FakeLoader),
            patch("stratum_worker.pipeline.ml_adapter.GraphSAGEMLAdapter", FakeMLAdapter),
            patch("stratum_worker.pipeline.adapters.SubprocessAFCEAdapter", FakeAFCEAdapter),
            patch("stratum_worker.pipeline.afce_input.prepare_afce_envelope_payload",
                  side_effect=lambda snapshot, job_configuration: {"afce_config": job_configuration["afce_config"]}),
            patch("stratum_worker.pipeline.intelligence_adapter.build_spectra_payload", return_value={}),
            patch("stratum_worker.pipeline.intelligence_adapter.StratumIntelligenceAdapter", FakeIntelAdapter),
            patch("stratum_worker.pipeline.persistence_adapter.SQLiteLineagePersistenceAdapter", FakePersistence),
        ):
            summary = build_demo_db(args)
        return summary, observed_calls, out_db

    def test_build_demo_db_applies_two_day_window_and_persists_primary_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary, calls, out_db = self._run_build_demo_db_with_fakes(pathlib.Path(tmp))
            # Multi-candidate execution ran both candidates.
            self.assertEqual([req["ring_id"] for req, _ in calls], ["ring-primary", "ring-secondary"])
            # Two-day AMLSim temporal window reached AFCE without being shadowed.
            for _, cfg in calls:
                self.assertEqual(cfg["gap_seconds"], 172800)
                self.assertEqual(cfg["horizon_seconds"], 172800)
                self.assertEqual(cfg["depth"], 2)
            # Persisted ring matches the primary candidate/request, not the last loop item.
            self.assertEqual(summary["ring_ids"], ["ring-primary"])
            conn = connect(str(out_db))
            try:
                rows = conn.execute("SELECT ring_id, score FROM candidate_rings").fetchall()
                self.assertEqual([(r[0], r[1]) for r in rows], [("ring-primary", 0.91)])
            finally:
                conn.close()

    def test_build_demo_db_respects_explicit_seed_transaction_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary, calls, _ = self._run_build_demo_db_with_fakes(
                pathlib.Path(tmp),
                seed_transaction_id="TX-EXPLICIT",
            )
            self.assertEqual(len(calls), 1)
            req, cfg = calls[0]
            self.assertEqual(req["ring_id"], "ring-secondary")
            self.assertEqual(req["seed_transaction_ids"], ["TX-EXPLICIT"])
            self.assertEqual(cfg["gap_seconds"], 172800)
            self.assertEqual(summary["ring_ids"], ["ring-secondary"])

    def test_build_demo_db_skips_path_limit_candidate_and_continues(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary, calls, out_db = self._run_build_demo_db_with_fakes(
                pathlib.Path(tmp),
                fail_ring_ids_path_limit={"ring-primary"},
            )
            self.assertEqual([req["ring_id"] for req, _ in calls], ["ring-primary", "ring-secondary"])
            self.assertEqual(summary["candidates_attempted"], 2)
            self.assertEqual(summary["candidates_succeeded"], 1)
            self.assertEqual(summary["candidates_skipped_path_limit"], ["ring-primary"])
            self.assertEqual(summary["ring_ids"], ["ring-secondary"])
            conn = connect(str(out_db))
            try:
                rows = conn.execute("SELECT ring_id FROM candidate_rings").fetchall()
                self.assertEqual([r[0] for r in rows], ["ring-secondary"])
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
