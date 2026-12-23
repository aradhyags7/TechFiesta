import json
import unittest
from pathlib import Path

from stratum_ml.graphs.snapshot import build_transaction_snapshot


FIXTURE = Path(__file__).resolve().parents[3] / "contracts/fixtures/minimal/transactions.json"


class TransactionSnapshotTest(unittest.TestCase):
    def setUp(self):
        self.records = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def snapshot(self, records, as_of="2026-01-01T10:05:00Z"):
        return build_transaction_snapshot(
            records, snapshot_id="snapshot-test", dataset_id="synthetic-01", as_of=as_of
        )

    def test_cutoff_is_inclusive_and_future_transfer_does_not_change_snapshot(self):
        early_cutoff = "2026-01-01T10:04:00Z"
        early = self.snapshot(self.records, early_cutoff)
        self.assertEqual(early, self.snapshot(self.records[:1], early_cutoff))
        self.assertEqual([row.transaction_id for row in early.transfers], ["TX-01"])

        later = self.snapshot(reversed(self.records))
        self.assertEqual((later.snapshot_id, later.dataset_id), ("snapshot-test", "synthetic-01"))
        self.assertEqual([row.transaction_id for row in later.transfers], ["TX-01", "TX-02"])
        transfer = later.transfers[1]
        self.assertEqual((transfer.source_account_id, transfer.destination_account_id), ("B", "C"))
        self.assertEqual((transfer.amount_minor, transfer.currency), (9000000, "INR"))
        self.assertEqual(transfer.timestamp, "2026-01-01T10:05:00Z")

    def test_repeated_ids_collapse_but_parallel_transfers_survive(self):
        first = self.records[0]
        parallel = dict(first, transaction_id="TX-03")
        snapshot = self.snapshot([parallel, first, dict(first)])
        self.assertEqual([row.transaction_id for row in snapshot.transfers], ["TX-01", "TX-03"])

    def test_conflicting_duplicate_is_rejected(self):
        first = self.records[0]
        with self.assertRaisesRegex(ValueError, "Conflicting records.*TX-01"):
            self.snapshot([first, dict(first, amount_minor=1)])

    def test_cutoff_preserves_sub_microsecond_precision(self):
        record = dict(self.records[0], timestamp="2026-01-01T10:00:00.000000002Z")
        early = self.snapshot([record], "2026-01-01T10:00:00.000000001Z")
        later = self.snapshot([record], "2026-01-01T10:00:00.0000000020Z")
        self.assertEqual(early.transfers, ())
        self.assertEqual(later.transfers[0].timestamp, record["timestamp"])

    def test_foreign_dataset_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "own dataset"):
            self.snapshot([dict(self.records[0], dataset_id="synthetic-02")])

    def test_invalid_cutoff_is_rejected_even_for_empty_input(self):
        with self.assertRaisesRegex(ValueError, "UTC timestamp"):
            self.snapshot([], "2026-01-01T10:05:00")
