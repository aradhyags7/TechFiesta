import unittest

from stratum_ml.evaluation.benchmark import build_h016_benchmark_record


class H016BenchmarkRecordTest(unittest.TestCase):
    def test_valid_record_with_baseline(self):
        record = build_h016_benchmark_record(
            benchmark_id="amlsim-24k-seed42-lgbm-top100",
            dataset_id="amlsim-24k",
            split="validation",
            model="lightgbm",
            model_version="baseline-v1",
            baseline="degree-heuristic",
            metric="top_100_hits",
            value=11,
            runs=1,
            synthetic=True,
        )
        self.assertEqual(
            record,
            {
                "schema_version": "1.0.0",
                "benchmark_id": "amlsim-24k-seed42-lgbm-top100",
                "dataset_id": "amlsim-24k",
                "split": "validation",
                "model": "lightgbm",
                "model_version": "baseline-v1",
                "baseline": "degree-heuristic",
                "metric": "top_100_hits",
                "value": 11.0,
                "runs": 1,
                "synthetic": True,
            },
        )

    def test_missing_baseline_is_omitted(self):
        record = build_h016_benchmark_record(
            benchmark_id="amlsim-24k-seed42-gsage-ap",
            dataset_id="amlsim-24k",
            split="validation",
            model="graphsage",
            model_version="std-attenuated-025",
            metric="average_precision",
            value=0.00781,
            runs=3,
        )
        self.assertNotIn("baseline", record)
        self.assertTrue(record["synthetic"])

    def test_rejects_invalid_values(self):
        kwargs = dict(
            benchmark_id="b1",
            dataset_id="amlsim-24k",
            split="validation",
            model="lightgbm",
            model_version="v1",
            metric="average_precision",
            value=0.5,
        )
        with self.assertRaisesRegex(ValueError, "finite"):
            build_h016_benchmark_record(**{**kwargs, "value": float("nan")})
        with self.assertRaisesRegex(ValueError, "finite"):
            build_h016_benchmark_record(**{**kwargs, "value": float("inf")})
        with self.assertRaisesRegex(ValueError, "positive integer"):
            build_h016_benchmark_record(**{**kwargs, "runs": 0})
        with self.assertRaisesRegex(ValueError, "non-empty string"):
            build_h016_benchmark_record(**{**kwargs, "baseline": "   "})
        with self.assertRaisesRegex(ValueError, "non-empty string"):
            build_h016_benchmark_record(**{**kwargs, "model": ""})
