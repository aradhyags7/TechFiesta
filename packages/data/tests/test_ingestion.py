"""Unit tests for JSON transaction dataset ingestion."""

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
REPO_ROOT = Path(__file__).resolve().parents[3]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from stratum_data.ingestion import (
    IngestionError,
    ingest_json_transactions,
    load_json_transactions,
)


class TestJsonIngestion(unittest.TestCase):
    def test_ingest_minimal_fixture_without_modifying_source(self) -> None:
        fixture = REPO_ROOT / "contracts" / "fixtures" / "minimal" / "transactions.json"
        before = hashlib.sha256(fixture.read_bytes()).hexdigest()

        valid, report = ingest_json_transactions(fixture)
        after = hashlib.sha256(fixture.read_bytes()).hexdigest()

        self.assertEqual(before, after)
        self.assertEqual(len(valid), 2)
        self.assertEqual(report.total_count, 2)
        self.assertEqual(report.valid_count, 2)
        self.assertEqual(report.invalid_count, 0)
        self.assertEqual([r["transaction_id"] for r in valid], ["TX-01", "TX-02"])

    def test_mixed_temp_file_preserves_invalid_records_and_indexes(self) -> None:
        payload = [
            {
                "schema_version": "1.0.0",
                "transaction_id": "TX-01",
                "dataset_id": "synthetic-01",
                "source_account_id": "A",
                "destination_account_id": "B",
                "amount_minor": 1000,
                "currency": "INR",
                "timestamp": "2026-01-01T10:00:00Z",
            },
            {
                "schema_version": "1.0.0",
                "transaction_id": "TX-02",
                "dataset_id": "synthetic-01",
                "source_account_id": "B",
                "destination_account_id": "C",
                "amount_minor": -10,
                "currency": "INR",
                "timestamp": "2026-01-01T10:05:00Z",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mixed.json"
            path.write_text(json.dumps(payload), encoding="utf-8")

            valid, report = ingest_json_transactions(path)
            self.assertEqual(len(valid), 1)
            self.assertEqual(report.total_count, 2)
            self.assertEqual(report.valid_count, 1)
            self.assertEqual(report.invalid_count, 1)
            self.assertEqual(report.invalid_records[0].index, 1)
            self.assertEqual(report.invalid_records[0].record["amount_minor"], -10)

    def test_missing_file_raises_ingestion_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does-not-exist.json"
            with self.assertRaises(IngestionError):
                load_json_transactions(missing)

    def test_malformed_json_raises_ingestion_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not valid json", encoding="utf-8")
            with self.assertRaises(IngestionError):
                load_json_transactions(bad)

    def test_invalid_top_level_structure_raises_ingestion_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            obj_file = Path(tmp) / "object.json"
            obj_file.write_text(json.dumps({"not": "a list"}), encoding="utf-8")
            with self.assertRaises(IngestionError):
                load_json_transactions(obj_file)


if __name__ == "__main__":
    unittest.main()
