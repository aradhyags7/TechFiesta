import json
import unittest
from dataclasses import replace
from pathlib import Path

from stratum_ml.features import build_account_features
from stratum_ml.graphs.snapshot import build_transaction_snapshot
from stratum_ml.training.split import AccountLabel, SplitBoundaries, build_chronological_split


FIXTURES = Path(__file__).with_name("fixtures")


class ChronologicalSplitTest(unittest.TestCase):
    def setUp(self):
        fixture = json.loads((FIXTURES / "chronological_split.json").read_text(encoding="utf-8"))
        labels = json.loads((FIXTURES / "chronological_labels.json").read_text(encoding="utf-8"))
        self.labels = [AccountLabel(**record) for record in labels]
        self.boundaries = SplitBoundaries(**fixture["boundaries"])
        self.batches = [
            build_account_features(
                build_transaction_snapshot(fixture["transactions"], dataset_id=fixture["dataset_id"], **snapshot),
                currency=fixture["currency"],
            )
            for snapshot in fixture["snapshots"]
        ]

    def test_fixture_partitions_by_cutoff_and_selects_only_confirmed_targets(self):
        split = build_chronological_split(self.batches, self.labels, boundaries=self.boundaries)
        self.assertEqual(split.dataset_id, "synthetic-l2")
        self.assertEqual(split.currency, "INR")
        self.assertEqual(split.boundaries, self.boundaries)
        self.assertEqual(split.feature_version, self.batches[0].feature_version)

        expected = (
            (split.train, self.batches[0], None),
            (split.validation, self.batches[1], "unknown"),
            (split.test, self.batches[2], "disputed"),
        )
        for partition, batch, excluded_status in expected:
            with self.subTest(snapshot_id=batch.snapshot_id):
                self.assertEqual([example.snapshot_id for example in partition.examples], [batch.snapshot_id] * 3)
                self.assertEqual([example.as_of for example in partition.examples], [batch.as_of] * 3)
                self.assertEqual(tuple(example.features for example in partition.examples), batch.rows)
                self.assertEqual([
                    (example.features.account_id, example.target) for example in partition.supervised_examples
                ], [("A", 0), ("B", 1)])
                excluded = partition.examples[2]
                self.assertEqual(excluded.label.status if excluded.label is not None else None, excluded_status)
                self.assertIsNone(excluded.target)

    def test_future_label_revisions_do_not_change_frozen_partitions(self):
        original = build_chronological_split(self.batches, self.labels, boundaries=self.boundaries)
        revisions = [
            AccountLabel("synthetic-l2", "l2-validation", "A", self.boundaries.test_start, "disputed"),
            AccountLabel("synthetic-l2", "l2-test", "B", self.boundaries.evaluation_end, "disputed"),
        ]
        replay = build_chronological_split(
            reversed(self.batches), reversed(self.labels + revisions + [self.labels[0]]), boundaries=self.boundaries
        )
        self.assertEqual(replay, original)

    def test_sub_microsecond_label_just_before_freeze_is_eligible(self):
        boundaries = replace(self.boundaries, validation_start="2026-01-03T00:00:00.000000002Z")
        labels = [
            AccountLabel("synthetic-l2", "l2-train", "A", "2026-01-03T00:00:00.000000001Z", "confirmed_positive"),
            AccountLabel("synthetic-l2", "l2-train", "B", boundaries.validation_start, "confirmed_negative"),
        ]
        split = build_chronological_split(self.batches[:1], labels, boundaries=boundaries)
        self.assertEqual([example.target for example in split.train.examples], [1, None, None])

    def test_conflicting_label_revisions_are_rejected(self):
        labels = [self.labels[0], replace(self.labels[0], status="confirmed_positive")]
        with self.assertRaisesRegex(ValueError, "Conflicting labels"):
            build_chronological_split(self.batches, labels, boundaries=self.boundaries)

    def test_invalid_label_status_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unsupported account label status"):
            replace(self.labels[0], status="unverified")

    def test_unmatched_labels_and_foreign_datasets_are_rejected(self):
        for label, error in (
            (replace(self.labels[0], account_id="missing"), "has no feature row"),
            (replace(self.labels[0], dataset_id="other"), "different dataset"),
        ):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, error):
                build_chronological_split(self.batches, [label], boundaries=self.boundaries)

    def test_incompatible_feature_inputs_are_rejected(self):
        first = self.batches[0]
        for batch, error in (
            (replace(first, dataset_id="other"), "one dataset and currency"),
            (replace(first, currency="USD"), "one dataset and currency"),
            (replace(first, feature_version="unknown"), "Unsupported feature registry"),
            (replace(first, as_of=self.boundaries.evaluation_end), "at or after evaluation_end"),
            (first, "Duplicate feature snapshot"),
            (replace(first, snapshot_id="duplicate-row", rows=first.rows + first.rows[:1]), "Duplicate account"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                build_chronological_split([first, batch], [], boundaries=self.boundaries)

    def test_boundaries_must_increase(self):
        boundaries = replace(self.boundaries, test_start=self.boundaries.validation_start)
        with self.assertRaisesRegex(ValueError, "validation_start < test_start < evaluation_end"):
            build_chronological_split(self.batches, [], boundaries=boundaries)
