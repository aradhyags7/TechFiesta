import json
import unittest
from dataclasses import replace
from pathlib import Path

from stratum_ml.baselines.rules import RULE_VERSION, RuleThresholds, score_rule_baseline
from stratum_ml.features import FEATURE_NAMES, AccountFeatureRow, build_account_features
from stratum_ml.graphs.snapshot import build_transaction_snapshot


FIXTURE = Path(__file__).resolve().parents[3] / "contracts/fixtures/minimal/transactions.json"


class RuleBaselineTest(unittest.TestCase):
    def setUp(self):
        self.records = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def features(self, records, as_of="2026-01-01T10:05:00Z"):
        snapshot = build_transaction_snapshot(
            records, snapshot_id="snapshot-test", dataset_id="synthetic-01", as_of=as_of
        )
        return build_account_features(snapshot, currency="INR")

    def test_cutoff_controls_fixture_flags_and_keeps_feature_evidence(self):
        early_cutoff = "2026-01-01T10:04:00Z"
        early = score_rule_baseline(self.features(self.records, early_cutoff))
        earlier_input = score_rule_baseline(self.features(self.records[:1], early_cutoff))
        self.assertEqual(early, earlier_input)
        self.assertEqual([(row.account_id, row.score, row.triggered_rules) for row in early.rows], [
            ("A", 0.0, ()), ("B", 0.0, ()),
        ])
        self.assertIsNone(early.rows[1].evaluations[0].triggered)
        self.assertIs(early.rows[1].evaluations[1].triggered, False)

        features = self.features(self.records)
        later = score_rule_baseline(features)
        self.assertEqual(later.rule_version, RULE_VERSION)
        self.assertEqual(later.feature_version, features.feature_version)
        self.assertEqual(
            (later.dataset_id, later.snapshot_id, later.as_of, later.currency),
            (features.dataset_id, features.snapshot_id, features.as_of, features.currency),
        )
        self.assertEqual([(row.account_id, row.score, row.triggered_rules) for row in later.rows], [
            ("A", 0.0, ()), ("B", 2 / 3, ("rapid_forwarding", "high_pass_through")), ("C", 0.0, ()),
        ])
        results = {evaluation.rule_id: evaluation for evaluation in later.rows[1].evaluations}
        self.assertEqual(results["rapid_forwarding"].features, (("median_forward_delay_minutes_7d", 5.0),))
        self.assertEqual(results["high_pass_through"].features, (("out_in_ratio_7d", 0.9),))
        self.assertEqual(results["high_velocity"].features, (("in_count_24h", 1), ("out_count_24h", 1)))
        self.assertIsNone(later.rows[0].evaluations[1].triggered)
        self.assertIs(later.rows[2].evaluations[1].triggered, False)

    def test_velocity_is_inclusive_and_counts_both_directions(self):
        inbound, outbound = self.records
        records = [dict(inbound, transaction_id=f"IN-{index}") for index in range(5)]
        records.extend(dict(outbound, transaction_id=f"OUT-{index}") for index in range(5))

        below = score_rule_baseline(self.features(records[:-1])).rows[1]
        at_limit = score_rule_baseline(self.features(records)).rows[1]

        self.assertNotIn("high_velocity", below.triggered_rules)
        self.assertIn("high_velocity", at_limit.triggered_rules)
        self.assertEqual(at_limit.score, 1.0)
        self.assertEqual(at_limit.evaluations[2].features, (("in_count_24h", 5), ("out_count_24h", 5)))

    def test_custom_thresholds_are_inclusive_and_follow_the_batch(self):
        thresholds = RuleThresholds(5.0, 0.90, 3)
        result = score_rule_baseline(self.features(self.records), thresholds=thresholds)
        self.assertEqual(result.thresholds, thresholds)
        self.assertEqual(result.rows[1].triggered_rules, ("rapid_forwarding", "high_pass_through"))

        strict = RuleThresholds(4.9, 0.91, 3)
        result = score_rule_baseline(self.features(self.records), thresholds=strict)
        self.assertEqual(result.rows[1].triggered_rules, ())

    def test_outflow_above_inflow_is_outside_pass_through_range(self):
        inbound, outbound = self.records
        records = [inbound, dict(outbound, amount_minor=inbound["amount_minor"] + 1)]
        row = score_rule_baseline(self.features(records)).rows[1]
        self.assertEqual(row.triggered_rules, ("rapid_forwarding",))

    def test_missing_inputs_are_explicit_and_never_increase_the_score(self):
        unavailable = AccountFeatureRow("D", (None,) * len(FEATURE_NAMES))
        batch = replace(self.features([]), rows=(unavailable,))
        result = score_rule_baseline(batch).rows[0]
        self.assertEqual(result.score, 0.0)
        self.assertEqual(result.triggered_rules, ())
        self.assertTrue(all(evaluation.triggered is None for evaluation in result.evaluations))

    def test_invalid_configuration_is_rejected(self):
        for options in (
            {"max_forward_delay_minutes": float("inf")},
            {"min_pass_through_ratio": 1.01},
            {"min_transfer_count_24h": 0},
            {"min_transfer_count_24h": 1.5},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                RuleThresholds(**options)

    def test_mismatched_feature_registry_is_rejected(self):
        batch = replace(self.features(self.records), feature_version="unknown-version")
        with self.assertRaisesRegex(ValueError, "Unsupported feature registry version"):
            score_rule_baseline(batch)
