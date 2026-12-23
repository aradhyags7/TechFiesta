"""Unit tests for timestamp and data normalization."""

from pathlib import Path
import sys
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
REPO_ROOT = Path(__file__).resolve().parents[3]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from stratum_data.ingestion import load_json_transactions
from stratum_data.preprocessing import (
    TimestampNormalizationError,
    normalize_and_validate_transactions,
    normalize_timestamp_to_utc,
)


def _tx(
    tx_id: str = "TX-01",
    timestamp: object = "2026-01-01T10:00:00Z",
    amount_minor: object = 10000000,
    currency: object = "INR",
) -> dict:
    return {
        "schema_version": "1.0.0",
        "transaction_id": tx_id,
        "dataset_id": "synthetic-01",
        "source_account_id": "A",
        "destination_account_id": "B",
        "amount_minor": amount_minor,
        "currency": currency,
        "timestamp": timestamp,
    }


class TestTimestampNormalization(unittest.TestCase):
    def test_utc_z_timestamp_preserved(self) -> None:
        self.assertEqual(
            normalize_timestamp_to_utc("2026-01-01T10:00:00Z"),
            "2026-01-01T10:00:00Z",
        )

    def test_positive_offset_converted_to_utc_z(self) -> None:
        self.assertEqual(
            normalize_timestamp_to_utc("2026-01-01T15:30:00+05:30"),
            "2026-01-01T10:00:00Z",
        )

    def test_negative_offset_converted_to_utc_z(self) -> None:
        self.assertEqual(
            normalize_timestamp_to_utc("2026-01-01T06:00:00-04:00"),
            "2026-01-01T10:00:00Z",
        )

    def test_fractional_seconds_preserved_in_utc_z(self) -> None:
        self.assertEqual(
            normalize_timestamp_to_utc("2026-01-01T15:30:00.123456+05:30"),
            "2026-01-01T10:00:00.123456Z",
        )

    def test_missing_timezone_rejected_as_ambiguous(self) -> None:
        with self.assertRaises(TimestampNormalizationError) as ctx:
            normalize_timestamp_to_utc("2026-01-01T10:00:00")
        self.assertIn("missing timezone", str(ctx.exception))

    def test_invalid_timestamps_rejected(self) -> None:
        for bad in ("", "not-a-timestamp", "2026-01-01", "2026-13-45T10:00:00Z", 12345, None):
            with self.subTest(value=bad):
                with self.assertRaises(TimestampNormalizationError):
                    normalize_timestamp_to_utc(bad)


class TestBatchNormalizationAndValidation(unittest.TestCase):
    def test_preserves_raw_records_original_timestamps_and_source_order(self) -> None:
        records = [
            _tx("TX-01", "2026-01-01T15:30:00+05:30"),
            _tx("TX-02", "2026-01-01T06:05:00-04:00"),
        ]
        result = normalize_and_validate_transactions(records)

        self.assertEqual(result.quality_report.total_count, 2)
        self.assertEqual(result.quality_report.valid_count, 2)
        self.assertEqual(result.quality_report.invalid_count, 0)

        self.assertEqual(
            [r["timestamp"] for r in result.valid_records],
            ["2026-01-01T10:00:00Z", "2026-01-01T10:05:00Z"],
        )
        self.assertEqual(
            [r.original_timestamp for r in result.normalized_records],
            ["2026-01-01T15:30:00+05:30", "2026-01-01T06:05:00-04:00"],
        )
        # Raw input records are not mutated.
        self.assertEqual(records[0]["timestamp"], "2026-01-01T15:30:00+05:30")
        self.assertEqual(
            result.normalized_records[0].raw_record["timestamp"],
            "2026-01-01T15:30:00+05:30",
        )
        # No extra fields added to canonical transactions.
        self.assertEqual(set(result.valid_records[0].keys()), set(records[0].keys()))

    def test_amount_remains_exact_integer_and_currency_not_repaired(self) -> None:
        exact_int = 9007199254740991
        records = [
            _tx("TX-01", "2026-01-01T10:00:00Z", amount_minor=exact_int, currency="INR"),
            _tx("TX-02", "2026-01-01T10:05:00Z", amount_minor=100, currency="inr"),
        ]
        result = normalize_and_validate_transactions(records)

        self.assertEqual(result.quality_report.valid_count, 1)
        self.assertEqual(result.quality_report.invalid_count, 1)
        self.assertIs(type(result.valid_records[0]["amount_minor"]), int)
        self.assertEqual(result.valid_records[0]["amount_minor"], exact_int)

        quarantined = result.quality_report.invalid_records[0]
        self.assertEqual(quarantined.index, 1)
        self.assertEqual(quarantined.record["currency"], "inr")
        self.assertIn("currency", {e.field for e in quarantined.errors})

    def test_mixed_normalization_and_validation_failures_preserve_indexes(self) -> None:
        records = [
            _tx("TX-01", "2026-01-01T15:30:00+05:30"),
            _tx("TX-02", "2026-01-01T10:00:00"),  # missing timezone -> quarantined at norm
            _tx("TX-03", "2026-01-01T10:05:00Z", amount_minor=-1),  # validator failure
            _tx("TX-04", "not-a-date"),  # invalid timestamp -> quarantined at norm
        ]
        result = normalize_and_validate_transactions(records)

        self.assertEqual(result.quality_report.total_count, 4)
        self.assertEqual(result.quality_report.valid_count, 1)
        self.assertEqual(result.quality_report.invalid_count, 3)
        self.assertEqual(
            [q.index for q in result.quality_report.invalid_records],
            [1, 2, 3],
        )
        self.assertEqual(result.valid_records[0]["transaction_id"], "TX-01")
        self.assertEqual(
            result.quality_report.invalid_records[0].record["timestamp"],
            "2026-01-01T10:00:00",
        )
        self.assertEqual(
            result.quality_report.invalid_records[1].record["amount_minor"],
            -1,
        )

    def test_composable_with_raw_json_ingestion(self) -> None:
        fixture = REPO_ROOT / "contracts" / "fixtures" / "minimal" / "transactions.json"
        raw_batch = load_json_transactions(fixture)
        result = normalize_and_validate_transactions(raw_batch.records)

        self.assertEqual(result.quality_report.total_count, 2)
        self.assertEqual(result.quality_report.valid_count, 2)
        self.assertEqual(result.quality_report.invalid_count, 0)
        self.assertEqual(
            [r["transaction_id"] for r in result.valid_records],
            ["TX-01", "TX-02"],
        )


if __name__ == "__main__":
    unittest.main()
