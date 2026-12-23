"""Unit tests for migration 004_transactions.sql and streaming transaction persistence."""

from __future__ import annotations

import json
import pathlib
import sqlite3
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.build_amlsim_demo_db import persist_transactions_from_jsonl
from stratum_api.database import apply_migrations, connect


def _tx(tx_id: str, ts: str = "2017-01-01T00:00:00Z", **overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "schema_version": "1.0.0",
        "dataset_id": "amlsim-test",
        "transaction_id": tx_id,
        "source_account_id": "1",
        "destination_account_id": "2",
        "amount_minor": 1000,
        "currency": "USD",
        "timestamp": ts,
    }
    row.update(overrides)
    return row


class TransactionsPersistenceTests(unittest.TestCase):
    def _make_conn(self, db_path: pathlib.Path) -> sqlite3.Connection:
        conn = connect(str(db_path))
        apply_migrations(conn)
        conn.execute("INSERT INTO datasets (dataset_id, created_at) VALUES (?, ?)", ("amlsim-test", "2017-01-01T00:00:00Z"))
        conn.commit()
        return conn

    def test_streams_in_batches_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            jsonl = root / "tx.jsonl"
            rows = [_tx(f"tx-{i}") for i in range(7)]
            jsonl.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
            conn = self._make_conn(root / "test.db")
            try:
                first = persist_transactions_from_jsonl(conn, jsonl, dataset_id="amlsim-test", batch_size=3)
                second = persist_transactions_from_jsonl(conn, jsonl, dataset_id="amlsim-test", batch_size=3)
                self.assertEqual(first, 7)
                self.assertEqual(second, 0)
                total = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
                self.assertEqual(total, 7)
            finally:
                conn.close()

    def test_cutoff_filters_later_timestamps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            jsonl = root / "tx.jsonl"
            rows = [_tx("tx-1", "2017-01-01T00:00:00Z"), _tx("tx-2", "2017-02-15T00:00:00Z")]
            jsonl.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
            conn = self._make_conn(root / "test.db")
            try:
                inserted = persist_transactions_from_jsonl(
                    conn, jsonl, dataset_id="amlsim-test", cutoff="2017-02-11T00:00:00Z"
                )
                self.assertEqual(inserted, 1)
            finally:
                conn.close()

    def test_rejects_invalid_records(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            jsonl = root / "bad.jsonl"
            jsonl.write_text(json.dumps(_tx("tx-bad", amount_minor=0)) + "\n", encoding="utf-8")
            conn = self._make_conn(root / "test.db")
            try:
                with self.assertRaisesRegex(ValueError, "amount_minor"):
                    persist_transactions_from_jsonl(conn, jsonl, dataset_id="amlsim-test")
            finally:
                conn.close()

    def test_enforces_foreign_key_constraint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            conn = connect(str(pathlib.Path(tmp) / "fk.db"))
            apply_migrations(conn)
            try:
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(
                        """
                        INSERT INTO transactions
                            (dataset_id, transaction_id, source_account_id, destination_account_id,
                             amount_minor, currency, timestamp, channel, schema_version)
                        VALUES ('missing-ds', 'tx-1', '1', '2', 100, 'USD', '2017-01-01T00:00:00Z', NULL, '1.0.0')
                        """
                    )
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
