"""End-to-end tests for the reproducible STRATUM data pipeline."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
REPO_ROOT = Path(__file__).resolve().parents[3]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from unittest import mock

from stratum_data.pipelines import PipelineConfig, PipelineError, run_data_pipeline
from stratum_data.storage import compute_file_sha256, read_manifest


def _tx(
    tx_id: str,
    src: str = "A",
    dst: str = "B",
    amount_minor: int = 1000,
    currency: str = "INR",
    timestamp: str = "2026-01-01T10:00:00Z",
    dataset_id: str = "synthetic-01",
) -> dict:
    return {
        "schema_version": "1.0.0",
        "transaction_id": tx_id,
        "dataset_id": dataset_id,
        "source_account_id": src,
        "destination_account_id": dst,
        "amount_minor": amount_minor,
        "currency": currency,
        "timestamp": timestamp,
    }


def _cfg(source: Path, out_dir: Path, as_of: str = "2026-01-01T10:05:00Z") -> PipelineConfig:
    return PipelineConfig(
        source_path=source,
        output_dir=out_dir,
        dataset_id="synthetic-01",
        dataset_version="1.0.0",
        mapping_id="synthetic-01-map",
        mapping_version="1.0.0",
        graph_id="GRAPH-01",
        as_of=as_of,
    )


class TestEndToEndPipeline(unittest.TestCase):
    def test_fully_valid_minimal_fixture_pipeline(self) -> None:
        fixture = REPO_ROOT / "contracts" / "fixtures" / "minimal" / "transactions.json"
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "run1"
            res = run_data_pipeline(_cfg(fixture, out_dir))

            self.assertEqual(res.counts["raw_total"], 2)
            self.assertEqual(res.counts["invalid_quarantined"], 0)
            self.assertEqual(res.counts["duplicate_suppressed"], 0)
            self.assertEqual(res.counts["conflict_quarantined"], 0)
            self.assertEqual(res.counts["retained_canonical"], 2)
            self.assertEqual(res.counts["snapshot_included"], 2)
            self.assertEqual(res.counts["snapshot_excluded_future"], 0)
            self.assertEqual(res.counts["feature_accounts"], 3)

            # Manifest and artifact hash consistency.
            self.assertEqual(res.manifest.source_sha256, compute_file_sha256(fixture))
            self.assertEqual(
                res.manifest.artifact_sha256,
                compute_file_sha256(res.parquet_result.path),
            )
            loaded_manifest = read_manifest(res.manifest_path)
            self.assertEqual(loaded_manifest, res.manifest)
            self.assertTrue((res.snapshot_dir / "snapshot.json").exists())
            self.assertTrue((res.snapshot_dir / "metadata.json").exists())
            self.assertTrue((res.snapshot_dir / "transactions.parquet").exists())

            # Feature provenance and strict envelope (no labels).
            prov = res.features.provenance
            self.assertEqual(prov.snapshot_id, res.snapshot.snapshot["snapshot_id"])
            self.assertEqual(prov.manifest_sha256, res.manifest.content_sha256())
            self.assertEqual(prov.as_of, "2026-01-01T10:05:00Z")
            for f_rec in res.features.features:
                self.assertEqual(
                    set(f_rec.keys()),
                    {"schema_version", "account_id", "as_of", "values"},
                )

    def test_invalid_duplicates_conflicts_ties_and_future_cutoff(self) -> None:
        payload = [
            _tx("TX-01", "A", "B", 1000, timestamp="2026-01-01T15:30:00+05:30"),  # idx 0 -> 10:00Z
            _tx("TX-01", "A", "B", 1000, timestamp="2026-01-01T10:00:00Z"),        # idx 1 -> exact dup of idx 0
            _tx("TX-02", "B", "C", 500, timestamp="2026-01-01T10:00:00Z"),         # idx 2 -> tied with idx 0
            _tx("TX-BAD", "A", "B", -5, timestamp="2026-01-01T10:01:00Z"),         # idx 3 -> invalid amount
            _tx("TX-CONF", "A", "B", 100, timestamp="2026-01-01T10:02:00Z"),       # idx 4 -> conflict
            _tx("TX-CONF", "A", "B", 200, timestamp="2026-01-01T10:02:00Z"),       # idx 5 -> conflict
            _tx("TX-FUT", "C", "D", 700, timestamp="2026-01-01T10:10:00Z"),        # idx 6 -> future (> 10:05Z)
        ]
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "mixed.json"
            src.write_text(json.dumps(payload), encoding="utf-8")
            res = run_data_pipeline(_cfg(src, Path(tmp) / "out", as_of="2026-01-01T10:05:00Z"))

            self.assertEqual(res.counts["raw_total"], 7)
            self.assertEqual(res.counts["invalid_quarantined"], 1)
            self.assertEqual(res.counts["duplicate_suppressed"], 1)
            self.assertEqual(res.counts["conflict_quarantined"], 2)
            self.assertEqual(res.counts["retained_canonical"], 3)
            self.assertEqual(res.counts["snapshot_included"], 2)
            self.assertEqual(res.counts["snapshot_excluded_future"], 1)

            # Original source indexes preserved across all diagnostics.
            self.assertEqual([q.index for q in res.quality_report.invalid_records], [3])
            self.assertEqual([d.duplicate_index for d in res.dedup_result.duplicates], [1])
            self.assertEqual(res.dedup_result.conflicts[0].indexes, (4, 5))
            self.assertEqual(
                res.dedup_result.ambiguous_timestamp_groups,
                {"2026-01-01T10:00:00Z": (0, 2)},
            )

    def test_empty_dataset_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "empty.json"
            src.write_text("[]", encoding="utf-8")
            res = run_data_pipeline(_cfg(src, Path(tmp) / "out"))

            self.assertEqual(res.counts["raw_total"], 0)
            self.assertEqual(res.counts["retained_canonical"], 0)
            self.assertEqual(res.counts["snapshot_included"], 0)
            self.assertEqual(res.counts["feature_accounts"], 0)
            self.assertEqual(res.features.features, ())

    def test_mixed_currency_rejected_in_features_stage(self) -> None:
        payload = [
            _tx("TX-01", "A", "B", 1000, currency="INR", timestamp="2026-01-01T10:00:00Z"),
            _tx("TX-02", "A", "B", 500, currency="USD", timestamp="2026-01-01T10:01:00Z"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "multicur.json"
            src.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaises(PipelineError) as ctx:
                run_data_pipeline(_cfg(src, Path(tmp) / "out"))
            self.assertEqual(ctx.exception.stage, "features")

    def test_deterministic_repeated_execution_and_safe_reuse(self) -> None:
        fixture = REPO_ROOT / "contracts" / "fixtures" / "minimal" / "transactions.json"
        with tempfile.TemporaryDirectory() as tmp:
            out1 = Path(tmp) / "run1"
            out2 = Path(tmp) / "run2"
            res1 = run_data_pipeline(_cfg(fixture, out1))
            res2 = run_data_pipeline(_cfg(fixture, out2))

            self.assertEqual(res1.source_sha256, res2.source_sha256)
            self.assertEqual(res1.features.features, res2.features.features)
            self.assertEqual(res1.counts, res2.counts)
            self.assertFalse(res1.artifacts_reused)
            self.assertFalse(res1.snapshot_reused)
            self.assertTrue((out1 / "run_complete.json").is_file())

            # Identical repeat execution on same output_dir safely reuses verified outputs.
            res_repeat = run_data_pipeline(_cfg(fixture, out1))
            self.assertTrue(res_repeat.artifacts_reused)
            self.assertTrue(res_repeat.snapshot_reused)
            self.assertEqual(
                res_repeat.snapshot.snapshot["snapshot_id"],
                res1.snapshot.snapshot["snapshot_id"],
            )
            self.assertEqual(res_repeat.features.features, res1.features.features)

    def test_changed_source_and_changed_cutoff_rejected_on_same_output_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            src1 = Path(tmp) / "src1.json"
            src2 = Path(tmp) / "src2.json"
            src1.write_text(json.dumps([_tx("TX-01", timestamp="2026-01-01T10:00:00Z")]), encoding="utf-8")
            src2.write_text(json.dumps([_tx("TX-01", amount_minor=2000, timestamp="2026-01-01T10:00:00Z")]), encoding="utf-8")

            run_data_pipeline(_cfg(src1, out_dir, as_of="2026-01-01T10:05:00Z"))

            with self.assertRaises(PipelineError) as ctx_src:
                run_data_pipeline(_cfg(src2, out_dir, as_of="2026-01-01T10:05:00Z"))
            self.assertEqual(ctx_src.exception.stage, "storage")

            with self.assertRaises(PipelineError) as ctx_cutoff:
                run_data_pipeline(_cfg(src1, out_dir, as_of="2026-01-01T10:10:00Z"))
            self.assertEqual(ctx_cutoff.exception.stage, "storage")

    def test_existing_snapshot_with_mismatched_metadata_rejected(self) -> None:
        fixture = REPO_ROOT / "contracts" / "fixtures" / "minimal" / "transactions.json"
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            res = run_data_pipeline(_cfg(fixture, out_dir))

            meta_path = res.snapshot_dir / "metadata.json"
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta["dataset_version"] = "9.9.9"
            meta_path.write_text(json.dumps(meta), encoding="utf-8")

            with self.assertRaises(PipelineError) as ctx:
                run_data_pipeline(_cfg(fixture, out_dir))
            self.assertEqual(ctx.exception.stage, "snapshot")

    def test_failure_after_parquet_and_manifest_creation_cleans_up_and_retries(self) -> None:
        fixture = REPO_ROOT / "contracts" / "fixtures" / "minimal" / "transactions.json"
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            cfg = _cfg(fixture, out_dir)

            # Failure after Parquet creation (manifest write fails).
            with mock.patch(
                "stratum_data.pipelines.end_to_end.write_manifest",
                side_effect=RuntimeError("simulated manifest failure"),
            ):
                with self.assertRaises(PipelineError) as ctx:
                    run_data_pipeline(cfg)
                self.assertEqual(ctx.exception.stage, "manifest")
            self.assertFalse(cfg.parquet_path.exists())
            self.assertFalse(cfg.manifest_path.exists())
            self.assertFalse(cfg.completion_marker_path.exists())

            # Failure after manifest creation (snapshot persist fails).
            with mock.patch(
                "stratum_data.pipelines.end_to_end.persist_snapshot",
                side_effect=RuntimeError("simulated snapshot failure"),
            ):
                with self.assertRaises(PipelineError) as ctx:
                    run_data_pipeline(cfg)
                self.assertEqual(ctx.exception.stage, "snapshot")
            self.assertFalse(cfg.parquet_path.exists())
            self.assertFalse(cfg.manifest_path.exists())
            self.assertFalse(cfg.completion_marker_path.exists())

            # Recoverable retry succeeds cleanly without overwrite_artifacts=True.
            res = run_data_pipeline(cfg)
            self.assertTrue(cfg.completion_marker_path.is_file())
            self.assertEqual(res.counts["retained_canonical"], 2)


if __name__ == "__main__":
    unittest.main()
