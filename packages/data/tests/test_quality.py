"""Unit tests for transaction batch validation quality reports."""

from pathlib import Path
import sys
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from stratum_data.validation import validate_transaction_batch


def _valid_tx(tx_id: str) -> dict:
    return {
        "schema_version": "1.0.0",
        "transaction_id": tx_id,
        "dataset_id": "synthetic-01",
        "source_account_id": "A",
        "destination_account_id": "B",
        "amount_minor": 1000,
        "currency": "INR",
        "timestamp": "2026-01-01T10:00:00Z",
    }


class TestQualityReport(unittest.TestCase):
    def test_empty_batch(self) -> None:
        valid, report = validate_transaction_batch([])
        self.assertEqual(valid, [])
        self.assertEqual(report.total_count, 0)
        self.assertEqual(report.valid_count, 0)
        self.assertEqual(report.invalid_count, 0)
        self.assertEqual(report.failure_counts, {})
        self.assertEqual(report.invalid_records, ())

    def test_fully_valid_batch(self) -> None:
        records = [_valid_tx("TX-01"), _valid_tx("TX-02")]
        valid, report = validate_transaction_batch(records)
        self.assertEqual(len(valid), 2)
        self.assertEqual(report.total_count, 2)
        self.assertEqual(report.valid_count, 2)
        self.assertEqual(report.invalid_count, 0)
        self.assertEqual(report.failure_counts, {})
        self.assertEqual(report.invalid_records, ())

    def test_fully_invalid_batch(self) -> None:
        bad1 = _valid_tx("TX-01")
        bad1["amount_minor"] = -1
        bad2 = _valid_tx("TX-02")
        bad2["currency"] = "inr"
        valid, report = validate_transaction_batch([bad1, bad2])
        self.assertEqual(valid, [])
        self.assertEqual(report.total_count, 2)
        self.assertEqual(report.valid_count, 0)
        self.assertEqual(report.invalid_count, 2)
        self.assertEqual(
            [item.index for item in report.invalid_records], [0, 1]
        )
        self.assertEqual(
            list(report.failure_counts.keys()),
            sorted(report.failure_counts.keys()),
        )

    def test_mixed_batch_preserves_indexes_and_counts(self) -> None:
        good = _valid_tx("TX-01")
        bad_amt = _valid_tx("TX-02")
        bad_amt["amount_minor"] = -5
        bad_amt_and_cur = _valid_tx("TX-03")
        bad_amt_and_cur["amount_minor"] = 0
        bad_amt_and_cur["currency"] = "xx"

        valid, report = validate_transaction_batch(
            [good, bad_amt, bad_amt_and_cur]
        )
        self.assertEqual(len(valid), 1)
        self.assertEqual(valid[0]["transaction_id"], "TX-01")
        self.assertEqual(report.total_count, 3)
        self.assertEqual(report.valid_count, 1)
        self.assertEqual(report.invalid_count, 2)
        self.assertEqual(
            report.total_count, report.valid_count + report.invalid_count
        )
        self.assertEqual(
            [item.index for item in report.invalid_records], [1, 2]
        )
        # Both invalid records hit the same amount_minor constraint message.
        self.assertEqual(
            sum(
                count
                for (field, _), count in report.failure_counts.items()
                if field == "amount_minor"
            ),
            2,
        )
        self.assertEqual(
            sum(
                count
                for (field, _), count in report.failure_counts.items()
                if field == "currency"
            ),
            1,
        )


if __name__ == "__main__":
    unittest.main()
