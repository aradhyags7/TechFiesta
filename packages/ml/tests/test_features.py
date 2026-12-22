import json
import unittest
from pathlib import Path

from stratum_ml.features import FEATURE_NAMES, FEATURE_VERSION, build_account_features
from stratum_ml.graphs.snapshot import build_transaction_snapshot


FIXTURE = Path(__file__).resolve().parents[3] / "contracts/fixtures/minimal/transactions.json"


class AccountFeatureTest(unittest.TestCase):
    def setUp(self):
        self.records = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def features(self, records, as_of="2026-01-01T10:05:00Z", **options):
        snapshot = build_transaction_snapshot(
            records, snapshot_id="snapshot-test", dataset_id="synthetic-01", as_of=as_of
        )
        return build_account_features(snapshot, currency="INR", **options)

    def test_fixture_produces_expected_feature_vectors_at_both_cutoffs(self):
        early_cutoff = "2026-01-01T10:04:00Z"
        early = self.features(self.records, early_cutoff)
        self.assertEqual(early, self.features(self.records[:1], early_cutoff))
        self.assertEqual([row.account_id for row in early.rows], ["A", "B"])
        self.assertEqual(early.rows[1].values, (1, 0, 1, 0, 10000000, 0, 1, 0, 0.0, None, 4.0, None))

        later = self.features(self.records)
        self.assertEqual([row.account_id for row in later.rows], ["A", "B", "C"])
        self.assertEqual(later.feature_version, FEATURE_VERSION)
        self.assertEqual((later.dataset_id, later.snapshot_id, later.currency), ("synthetic-01", "snapshot-test", "INR"))
        self.assertEqual(later.as_of, "2026-01-01T10:05:00Z")
        self.assertEqual(tuple(later.rows[1].as_dict()), FEATURE_NAMES)
        self.assertEqual(later.rows[1].values, (1, 1, 1, 1, 10000000, 9000000, 1, 1, 0.9, 5.0, 0.0, None))
        self.assertIsNone(later.rows[0].as_dict()["out_in_ratio_7d"])

    def test_windows_exclude_start_and_keep_last_activity_outside_windows(self):
        transfer = self.records[0]
        batch = self.features([
            dict(transfer, transaction_id="7d-start", timestamp="2025-12-25T10:05:00Z", source_account_id="D"),
            dict(transfer, transaction_id="7d-inside", timestamp="2025-12-25T10:05:00.000000001Z"),
            dict(transfer, transaction_id="24h-start", timestamp="2025-12-31T10:05:00Z"),
            dict(transfer, transaction_id="24h-inside", timestamp="2025-12-31T10:05:00.000000001Z"),
        ])
        rows = {row.account_id: row.as_dict() for row in batch.rows}
        self.assertEqual(rows["B"]["in_count_24h"], 1)
        self.assertEqual(rows["B"]["in_count_7d"], 3)
        self.assertEqual(rows["B"]["unique_senders_7d"], 1)
        self.assertEqual(rows["D"]["out_count_7d"], 0)
        self.assertEqual(rows["D"]["minutes_since_last_activity"], 7 * 24 * 60)

    def test_forwarding_proxy_uses_next_strictly_later_outgoing_transfer(self):
        receipt, outgoing = self.records
        batch = self.features([
            receipt,
            dict(outgoing, transaction_id="tied", timestamp=receipt["timestamp"]),
            dict(receipt, transaction_id="second-receipt", timestamp="2026-01-01T10:02:00Z"),
            outgoing,
        ])
        row = batch.rows[1].as_dict()
        self.assertEqual(row["median_forward_delay_minutes_7d"], 4.0)
        self.assertEqual(row["unique_recipients_7d"], 1)

    def test_amounts_counts_and_activity_use_only_selected_currency(self):
        batch = self.features([self.records[0], dict(self.records[1], currency="USD")])
        self.assertEqual([row.account_id for row in batch.rows], ["A", "B"])
        row = batch.rows[1].as_dict()
        self.assertEqual(row["out_amount_minor_7d"], 0)
        self.assertEqual(row["out_count_24h"], 0)
        self.assertEqual(row["minutes_since_last_activity"], 5.0)

    def test_inactive_roster_rows_use_zero_counts_and_explicit_missing_values(self):
        batch = self.features(
            [],
            account_ids=["A", "B"],
            account_opened_at={
                "A": "2025-12-31T10:05:00Z",
                "B": "2026-01-01T10:06:00Z",
                "C": "2025-12-31T10:05:00Z",
            },
        )
        self.assertEqual([row.account_id for row in batch.rows], ["A", "B"])
        self.assertEqual(batch.rows[0].values, (0, 0, 0, 0, 0, 0, 0, 0, None, None, None, 1.0))
        self.assertIsNone(batch.rows[1].as_dict()["account_age_days"])
