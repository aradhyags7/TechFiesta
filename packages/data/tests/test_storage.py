"""Unit tests for canonical Arrow/Parquet transaction storage."""

import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from stratum_data.storage import (
    SCHEMA_TITLE,
    SCHEMA_VERSION,
    TRANSACTION_FIELD_SPECS,
    ParquetDependencyError,
    StorageError,
    build_transaction_arrow_schema,
    read_transactions_parquet,
    write_transactions_parquet,
)

PYARROW_AVAILABLE = importlib.util.find_spec("pyarrow") is not None


def _tx(
    tx_id: str,
    timestamp: str = "2026-01-01T10:00:00Z",
    amount_minor: int = 10000000,
    channel: str | None = None,
) -> dict:
    record = {
        "schema_version": "1.0.0",
        "transaction_id": tx_id,
        "dataset_id": "synthetic-01",
        "source_account_id": "A",
        "destination_account_id": "B",
        "amount_minor": amount_minor,
        "currency": "INR",
        "timestamp": timestamp,
    }
    if channel is not None:
        record["channel"] = channel
    return record


class TestStorageContractAlwaysAvailable(unittest.TestCase):
    def test_field_specs_match_domain_transaction_schema(self) -> None:
        self.assertEqual(SCHEMA_TITLE, "domain/transaction")
        self.assertEqual(SCHEMA_VERSION, "1.0.0")
        names = [name for name, _, _ in TRANSACTION_FIELD_SPECS]
        self.assertEqual(
            names,
            [
                "schema_version",
                "transaction_id",
                "source_account_id",
                "destination_account_id",
                "amount_minor",
                "currency",
                "timestamp",
                "dataset_id",
                "channel",
            ],
        )
        nullable_map = {name: nullable for name, _, nullable in TRANSACTION_FIELD_SPECS}
        self.assertTrue(nullable_map["channel"])
        for req in names[:-1]:
            self.assertFalse(nullable_map[req])

    def test_invalid_record_rejected_before_writing(self) -> None:
        bad = _tx("TX-01", amount_minor=-1)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "invalid.parquet"
            with self.assertRaises(StorageError):
                write_transactions_parquet([bad], target)
            self.assertFalse(target.exists())

    @unittest.skipIf(PYARROW_AVAILABLE, "Tests missing-dependency error path")
    def test_missing_pyarrow_raises_clear_dependency_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "tx.parquet"
            with self.assertRaises(ParquetDependencyError):
                write_transactions_parquet([_tx("TX-01")], target)


@unittest.skipUnless(PYARROW_AVAILABLE, "pyarrow is not installed in this environment")
class TestParquetRoundTrip(unittest.TestCase):
    def test_round_trip_preserves_values_optional_channel_and_order(self) -> None:
        records = [
            _tx("TX-01", "2026-01-01T10:00:00Z", amount_minor=9007199254740991, channel="UPI"),
            _tx("TX-02", "2026-01-01T10:05:00.123456Z", amount_minor=500),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "tx.parquet"
            write_meta = write_transactions_parquet(records, target)
            self.assertEqual(write_meta.record_count, 2)
            self.assertGreater(write_meta.file_size_bytes, 0)
            self.assertEqual(write_meta.schema_version, "1.0.0")

            loaded, read_meta = read_transactions_parquet(target)
            self.assertEqual(loaded, records)
            self.assertEqual(read_meta.record_count, 2)
            self.assertIs(type(loaded[0]["amount_minor"]), int)
            self.assertNotIn("channel", loaded[1])

    def test_empty_dataset_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "empty.parquet"
            meta = write_transactions_parquet([], target)
            self.assertEqual(meta.record_count, 0)
            loaded, read_meta = read_transactions_parquet(target)
            self.assertEqual(loaded, [])
            self.assertEqual(read_meta.schema_version, "1.0.0")

    def test_existing_file_protection_and_explicit_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "tx.parquet"
            write_transactions_parquet([_tx("TX-01")], target)
            with self.assertRaises(StorageError):
                write_transactions_parquet([_tx("TX-02")], target, overwrite=False)
            write_transactions_parquet([_tx("TX-02")], target, overwrite=True)
            loaded, _ = read_transactions_parquet(target)
            self.assertEqual([r["transaction_id"] for r in loaded], ["TX-02"])

    def test_schema_metadata_present(self) -> None:
        schema = build_transaction_arrow_schema()
        self.assertEqual(schema.metadata[b"stratum.schema_version"], b"1.0.0")
        self.assertEqual(schema.metadata[b"stratum.schema_title"], b"domain/transaction")


if __name__ == "__main__":
    unittest.main()
