import unittest
from dataclasses import replace

from stratum_ml.evaluation.preflight import summarize_split_coverage
from stratum_ml.training.split import SplitPartition, build_chronological_split
from synthetic_split_fixture import load_chronological_fixture


class SplitCoverageTest(unittest.TestCase):
    def setUp(self):
        batches, labels, boundaries = load_chronological_fixture()
        self.split = build_chronological_split(batches, labels, boundaries=boundaries)

    def test_counts_labels_as_of_each_freeze_and_distinguishes_missing_from_zero(self):
        report = summarize_split_coverage(self.split)
        self.assertEqual(report.unique_accounts, 3)
        self.assertEqual(report.boundaries, self.split.boundaries)
        for partition in (report.train, report.validation, report.test):
            self.assertEqual((partition.rows, partition.accounts, partition.snapshots), (3, 3, 1))
            self.assertEqual((partition.confirmed_positive, partition.confirmed_negative), (1, 1))
            self.assertTrue(partition.has_both_classes)
            self.assertEqual(partition.missing_by_feature["account_age_days"], 3)
            self.assertEqual(partition.missing_by_feature["in_count_24h"], 0)
        self.assertEqual((report.train.unavailable, report.train.unknown, report.train.disputed), (1, 0, 0))
        self.assertEqual((report.validation.unavailable, report.validation.unknown, report.validation.disputed), (0, 1, 0))
        self.assertEqual((report.test.unavailable, report.test.unknown, report.test.disputed), (0, 0, 1))

    def test_flags_empty_and_single_class_cohorts(self):
        no_positive = tuple(row for row in self.split.test.examples if row.target != 1)
        report = summarize_split_coverage(replace(
            self.split, validation=SplitPartition(()), test=SplitPartition(no_positive)
        ))
        self.assertFalse(report.validation.has_both_classes)
        self.assertEqual(report.validation.rows, 0)
        self.assertFalse(report.test.has_both_classes)
        self.assertEqual(report.test.confirmed_negative, 1)
        self.assertEqual(report.test.disputed, 1)
