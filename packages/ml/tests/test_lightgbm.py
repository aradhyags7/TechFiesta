import math
import unittest
from dataclasses import replace
from unittest.mock import patch

import numpy as np

from stratum_ml.baselines.lightgbm import LightGBMConfig, score_lightgbm, train_lightgbm
from stratum_ml.explainability.lightgbm_shap import explain_lightgbm
from stratum_ml.features import FEATURE_NAMES
from stratum_ml.training.split import SplitPartition, build_chronological_split
from synthetic_split_fixture import load_chronological_fixture


SMOKE_CONFIG = LightGBMConfig(boosting_rounds=12, min_data_in_leaf=1, min_data_in_bin=1)


class LightGBMBaselineTest(unittest.TestCase):
    def setUp(self):
        self.batches, labels, boundaries = load_chronological_fixture()
        self.split = build_chronological_split(self.batches, labels, boundaries=boundaries)

    def train(self, split):
        return train_lightgbm(split, model_version="lightgbm-fixture-v1", config=SMOKE_CONFIG)

    def test_trains_real_trees_and_scores_every_held_out_account(self):
        model = self.train(self.split)
        self.assertEqual((model.training_positives, model.training_negatives), (1, 1))
        self.assertEqual(tuple(model.booster.feature_name()), FEATURE_NAMES)
        self.assertGreater(model.booster.num_trees(), 1)

        for batch in self.batches[1:]:
            with self.subTest(snapshot=batch.snapshot_id):
                scored = score_lightgbm(model, batch)
                self.assertEqual(scored.model_version, "lightgbm-fixture-v1")
                self.assertEqual(scored.dataset_id, batch.dataset_id)
                self.assertEqual(scored.snapshot_id, batch.snapshot_id)
                self.assertEqual(scored.as_of, batch.as_of)
                self.assertEqual(scored.feature_version, batch.feature_version)
                self.assertEqual(scored.currency, batch.currency)
                self.assertEqual([row.account_id for row in scored.rows], ["A", "B", "C"])
                for row in scored.rows:
                    self.assertTrue(math.isfinite(row.score))
                    self.assertLessEqual(0.0, row.score)
                    self.assertLessEqual(row.score, 1.0)

    def test_ineligible_training_rows_and_held_out_rows_do_not_affect_fit(self):
        model = self.train(self.split)
        training_only = replace(
            self.split,
            train=SplitPartition(self.split.train.supervised_examples),
            validation=SplitPartition(()),
            test=SplitPartition(()),
        )
        trained_on_confirmed_rows = self.train(training_only)
        self.assertEqual(model.booster.model_to_string(), trained_on_confirmed_rows.booster.model_to_string())
        self.assertEqual(
            score_lightgbm(model, self.batches[2]),
            score_lightgbm(trained_on_confirmed_rows, self.batches[2]),
        )

    def test_training_requires_both_confirmed_classes(self):
        without_negatives = SplitPartition(tuple(
            example for example in self.split.train.examples if example.target != 0
        ))
        with self.assertRaisesRegex(ValueError, "confirmed positive and negative"):
            self.train(replace(self.split, train=without_negatives))

    def test_scoring_rejects_incompatible_features_and_earlier_snapshots(self):
        model = self.train(self.split)
        earlier, valid, _ = self.batches
        short_row = replace(valid.rows[0], values=valid.rows[0].values[:-1])
        for batch, error in (
            (replace(valid, feature_version="other"), "Unsupported feature registry"),
            (replace(valid, dataset_id="other"), "same dataset and currency"),
            (replace(valid, currency="USD"), "same dataset and currency"),
            (replace(valid, rows=(short_row,)), "Wrong feature count"),
            (earlier, "precedes the training freeze"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                score_lightgbm(model, batch)

    def test_empty_scoring_batch_returns_no_rows(self):
        model = self.train(self.split)
        empty = replace(self.batches[1], rows=())
        result = score_lightgbm(model, empty)
        self.assertEqual(result.snapshot_id, empty.snapshot_id)
        self.assertEqual(result.rows, ())

    def test_shap_reconstructs_every_held_out_margin_and_score(self):
        model = self.train(self.split)
        for batch in self.batches[1:]:
            with self.subTest(snapshot=batch.snapshot_id):
                explained = explain_lightgbm(model, batch)
                scored = score_lightgbm(model, batch)
                self.assertEqual(explained.dataset_id, scored.dataset_id)
                self.assertEqual(explained.snapshot_id, scored.snapshot_id)
                self.assertEqual(explained.as_of, scored.as_of)
                self.assertEqual(explained.currency, scored.currency)
                self.assertEqual(explained.feature_version, scored.feature_version)
                self.assertEqual(explained.model_version, scored.model_version)
                for row, score, features in zip(explained.rows, scored.rows, batch.rows, strict=True):
                    self.assertEqual(row.account_id, score.account_id)
                    self.assertEqual(tuple(item.feature_name for item in row.contributions), FEATURE_NAMES)
                    self.assertEqual(tuple(item.feature_value for item in row.contributions), features.values)
                    self.assertTrue(any(item.shap_value != 0.0 for item in row.contributions))
                    reconstructed = row.base_value + math.fsum(item.shap_value for item in row.contributions)
                    self.assertAlmostEqual(reconstructed, row.raw_margin, places=10)
                    self.assertAlmostEqual(1.0 / (1.0 + math.exp(-reconstructed)), score.score, places=12)

    def test_explanations_use_the_same_scoring_eligibility_checks(self):
        model = self.train(self.split)
        with self.assertRaisesRegex(ValueError, "precedes the training freeze"):
            explain_lightgbm(model, self.batches[0])
        with self.assertRaisesRegex(ValueError, "Unsupported feature registry"):
            explain_lightgbm(model, replace(self.batches[1], feature_version="other"))

    def test_empty_explanation_batch_returns_no_rows(self):
        model = self.train(self.split)
        empty = replace(self.batches[1], rows=())
        with patch.object(model.booster, "predict") as predict:
            result = explain_lightgbm(model, empty)
        predict.assert_not_called()
        self.assertEqual(result.snapshot_id, empty.snapshot_id)
        self.assertEqual(result.rows, ())

    def test_non_additive_contributions_are_rejected(self):
        model = self.train(self.split)
        batch = self.batches[1]
        contributions = np.zeros((len(batch.rows), len(FEATURE_NAMES) + 1))
        margins = np.ones(len(batch.rows))
        with patch.object(model.booster, "predict", side_effect=[contributions, margins]):
            with self.assertRaisesRegex(ValueError, "SHAP contributions do not add up.*'A'"):
                explain_lightgbm(model, batch)
