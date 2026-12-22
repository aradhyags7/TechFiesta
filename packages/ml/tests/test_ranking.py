import unittest
from dataclasses import replace

from run_benchmark_fixture import run_fixture
from stratum_ml.baselines.lightgbm import LightGBMAccountScore, LightGBMScoreBatch
from stratum_ml.evaluation.benchmark import run_account_benchmark
from stratum_ml.evaluation.ranking import evaluate_test_ranking, evaluate_validation_ranking
from stratum_ml.training.split import SplitPartition, build_chronological_split
from synthetic_split_fixture import load_chronological_fixture, load_label_fixture, load_snapshot_fixture


class RankingTest(unittest.TestCase):
    def setUp(self):
        self.batches, labels, boundaries = load_chronological_fixture()
        self.split = build_chronological_split(self.batches, labels, boundaries=boundaries)
        batch = self.batches[2]
        self.scores = LightGBMScoreBatch(
            dataset_id=batch.dataset_id,
            snapshot_id=batch.snapshot_id,
            as_of=batch.as_of,
            currency=batch.currency,
            feature_version=batch.feature_version,
            model_version="ranking-test",
            rows=(LightGBMAccountScore("C", 1.0), LightGBMAccountScore("B", 0.9), LightGBMAccountScore("A", 0.8)),
        )

    def test_disputed_account_is_scored_but_excluded_from_ranking(self):
        metrics = evaluate_test_ranking(self.split, [self.scores], review_budget=1)
        self.assertEqual((metrics.scored_count, metrics.eligible_count, metrics.positive_count), (3, 2, 1))
        self.assertEqual(metrics.reviewed_count, 1)
        self.assertEqual((metrics.average_precision, metrics.precision_at_k, metrics.recall_at_k), (1.0, 1.0, 1.0))

    def test_average_precision_groups_equal_scores_and_top_k_is_deterministic(self):
        first, second, third = self.split.test.examples
        confirmed = replace(third, label=replace(third.label, status="confirmed_positive"))
        split = replace(self.split, test=SplitPartition((first, second, confirmed)))
        tied = replace(self.scores, rows=(
            LightGBMAccountScore("C", 0.8), LightGBMAccountScore("B", 0.9), LightGBMAccountScore("A", 0.9),
        ))
        result = evaluate_test_ranking(split, [tied], review_budget=1)
        reversed_result = evaluate_test_ranking(split, [replace(tied, rows=tied.rows[::-1])], review_budget=1)
        self.assertEqual(result, reversed_result)
        self.assertAlmostEqual(result.average_precision, 7 / 12)
        self.assertEqual((result.precision_at_k, result.recall_at_k), (0.0, 0.0))

    def test_no_confirmed_positive_leaves_average_precision_and_recall_undefined(self):
        first, second, third = self.split.test.examples
        split = replace(self.split, test=SplitPartition((first, replace(second, label=None), third)))
        result = evaluate_test_ranking(split, [self.scores], review_budget=3)
        self.assertEqual(result.reviewed_count, 1)
        self.assertEqual(result.precision_at_k, 0.0)
        self.assertIsNone(result.average_precision)
        self.assertIsNone(result.recall_at_k)

    def test_validation_ranking_requires_validation_scores(self):
        batch = self.batches[1]
        validation_scores = replace(self.scores, snapshot_id=batch.snapshot_id, as_of=batch.as_of)
        result = evaluate_validation_ranking(self.split, [validation_scores], review_budget=1)
        self.assertEqual((result.scored_count, result.eligible_count), (3, 2))
        with self.assertRaisesRegex(ValueError, "match a validation snapshot"):
            evaluate_validation_ranking(self.split, [self.scores], review_budget=1)

    def test_rejects_incomplete_or_mismatched_scores(self):
        for batch, error in (
            (replace(self.scores, as_of=self.batches[1].as_of), "match a test snapshot and cutoff"),
            (replace(self.scores, currency="USD"), "match the test dataset"),
            (replace(self.scores, rows=self.scores.rows[1:]), "Missing scores for 1 test rows"),
            (replace(self.scores, rows=self.scores.rows + self.scores.rows[:1]), "duplicate test score"),
            (replace(self.scores, rows=(LightGBMAccountScore("C", float("nan")),)), "finite test score"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                evaluate_test_ranking(self.split, [batch], review_budget=1)

    def test_fitted_models_evaluate_on_the_same_test_cohort(self):
        report = run_fixture()
        self.assertEqual(report.dataset_version, "chronological-fixture-v1")
        self.assertTrue(report.coverage.train.has_both_classes)
        self.assertEqual(report.coverage.test.disputed, 1)
        for result, version in ((report.lightgbm, "lightgbm-fixture-v1"), (report.graphsage, "graphsage-fixture-v1")):
            with self.subTest(model_version=version):
                self.assertEqual(result.model_version, version)
                self.assertEqual(result.boundaries, self.split.boundaries)
                self.assertEqual((result.scored_count, result.eligible_count, result.positive_count), (3, 2, 1))
                self.assertEqual((result.review_budget, result.reviewed_count), (1, 1))
                self.assertIsNotNone(result.average_precision)
                self.assertIsNotNone(result.recall_at_k)

    def test_benchmark_rejects_a_snapshot_with_the_wrong_cutoff(self):
        snapshots, batches, boundaries = load_snapshot_fixture()
        snapshots[2] = replace(snapshots[2], as_of=batches[1].as_of)
        with self.assertRaisesRegex(ValueError, "snapshot dataset, ID, and cutoff"):
            run_account_benchmark(
                zip(snapshots, batches, strict=True), load_label_fixture(),
                dataset_version="chronological-fixture-v1", boundaries=boundaries, review_budget=1,
                lightgbm_version="lightgbm-fixture-v1", graphsage_version="graphsage-fixture-v1",
            )
