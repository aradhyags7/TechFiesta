"""Unit tests for canonical transaction and snapshot validation."""

import json
from pathlib import Path
import sys
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
REPO_ROOT = Path(__file__).resolve().parents[3]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from stratum_data.validation import validate_snapshot, validate_transaction


def _valid_tx() -> dict:
    return {
        "schema_version": "1.0.0",
        "transaction_id": "TX-01",
        "dataset_id": "synthetic-01",
        "source_account_id": "A",
        "destination_account_id": "B",
        "amount_minor": 10000000,
        "currency": "INR",
        "timestamp": "2026-01-01T10:00:00Z",
    }


def _valid_snapshot() -> dict:
    return {
        "schema_version": "1.0.0",
        "snapshot_id": "SNAP-01",
        "graph_id": "GRAPH-01",
        "as_of": "2026-01-01T10:05:00Z",
    }


class TestTransactionValidation(unittest.TestCase):
    def test_valid_example_file_passes(self) -> None:
        path = REPO_ROOT / "contracts" / "examples" / "valid" / "transaction.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        result = validate_transaction(record)
        self.assertTrue(result.is_valid, result.errors)

    def test_minimal_fixture_records_pass(self) -> None:
        path = REPO_ROOT / "contracts" / "fixtures" / "minimal" / "transactions.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        for record in records:
            result = validate_transaction(record)
            self.assertTrue(result.is_valid, result.errors)

    def test_invalid_example_file_fails(self) -> None:
        path = REPO_ROOT / "contracts" / "examples" / "invalid" / "transaction.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        result = validate_transaction(record)
        self.assertFalse(result.is_valid)
        self.assertIn("amount_minor", {e.field for e in result.errors})

    def test_optional_channel_valid_and_invalid(self) -> None:
        tx = _valid_tx()
        tx["channel"] = "UPI"
        self.assertTrue(validate_transaction(tx).is_valid)

        tx["channel"] = ""
        res = validate_transaction(tx)
        self.assertFalse(res.is_valid)
        self.assertIn("channel", {e.field for e in res.errors})

    def test_missing_and_extra_fields_fail(self) -> None:
        tx = _valid_tx()
        del tx["currency"]
        res = validate_transaction(tx)
        self.assertFalse(res.is_valid)
        self.assertIn("currency", {e.field for e in res.errors})

        tx2 = _valid_tx()
        tx2["unexpected"] = "nope"
        res2 = validate_transaction(tx2)
        self.assertFalse(res2.is_valid)
        self.assertIn("unexpected", {e.field for e in res2.errors})

    def test_wrong_schema_version_fails(self) -> None:
        tx = _valid_tx()
        tx["schema_version"] = "2.0.0"
        res = validate_transaction(tx)
        self.assertFalse(res.is_valid)
        self.assertIn("schema_version", {e.field for e in res.errors})

    def test_invalid_amounts_fail(self) -> None:
        for bad_amount in (0, -1, 10.5, True, "100", 9007199254740992):
            with self.subTest(amount=bad_amount):
                tx = _valid_tx()
                tx["amount_minor"] = bad_amount
                res = validate_transaction(tx)
                self.assertFalse(res.is_valid)
                self.assertIn("amount_minor", {e.field for e in res.errors})

    def test_invalid_currency_fails(self) -> None:
        for bad_currency in ("inr", "IN", "INRR", "123", "", 840):
            with self.subTest(currency=bad_currency):
                tx = _valid_tx()
                tx["currency"] = bad_currency
                res = validate_transaction(tx)
                self.assertFalse(res.is_valid)
                self.assertIn("currency", {e.field for e in res.errors})

    def test_non_utc_or_invalid_timestamp_fails(self) -> None:
        for bad_ts in (
            "2026-01-01T10:00:00+05:30",
            "2026-01-01T10:00:00",
            "not-a-timestampZ",
            123456,
        ):
            with self.subTest(timestamp=bad_ts):
                tx = _valid_tx()
                tx["timestamp"] = bad_ts
                res = validate_transaction(tx)
                self.assertFalse(res.is_valid)
                self.assertIn("timestamp", {e.field for e in res.errors})

    def test_empty_required_ids_fail(self) -> None:
        for field in (
            "transaction_id",
            "source_account_id",
            "destination_account_id",
            "dataset_id",
        ):
            with self.subTest(field=field):
                tx = _valid_tx()
                tx[field] = ""
                res = validate_transaction(tx)
                self.assertFalse(res.is_valid)
                self.assertIn(field, {e.field for e in res.errors})

    def test_non_dict_input_fails(self) -> None:
        res = validate_transaction(["not", "a", "dict"])
        self.assertFalse(res.is_valid)
        self.assertEqual(res.errors[0].field, "$")


class TestSnapshotValidation(unittest.TestCase):
    def test_valid_snapshot_passes(self) -> None:
        res = validate_snapshot(_valid_snapshot())
        self.assertTrue(res.is_valid, res.errors)

    def test_missing_and_extra_fields_fail(self) -> None:
        snap = _valid_snapshot()
        del snap["graph_id"]
        res = validate_snapshot(snap)
        self.assertFalse(res.is_valid)
        self.assertIn("graph_id", {e.field for e in res.errors})

        snap2 = _valid_snapshot()
        snap2["extra"] = 1
        res2 = validate_snapshot(snap2)
        self.assertFalse(res2.is_valid)
        self.assertIn("extra", {e.field for e in res2.errors})

    def test_wrong_schema_version_fails(self) -> None:
        snap = _valid_snapshot()
        snap["schema_version"] = "0.9.0"
        res = validate_snapshot(snap)
        self.assertFalse(res.is_valid)
        self.assertIn("schema_version", {e.field for e in res.errors})

    def test_invalid_as_of_fails(self) -> None:
        snap = _valid_snapshot()
        snap["as_of"] = "2026-01-01T10:05:00+00:00"
        res = validate_snapshot(snap)
        self.assertFalse(res.is_valid)
        self.assertIn("as_of", {e.field for e in res.errors})

    def test_empty_ids_and_non_dict_fail(self) -> None:
        for field in ("snapshot_id", "graph_id"):
            with self.subTest(field=field):
                snap = _valid_snapshot()
                snap[field] = ""
                res = validate_snapshot(snap)
                self.assertFalse(res.is_valid)
                self.assertIn(field, {e.field for e in res.errors})

        self.assertFalse(validate_snapshot(None).is_valid)


if __name__ == "__main__":
    unittest.main()
