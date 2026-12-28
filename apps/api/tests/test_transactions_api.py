"""Tests for GET /api/v1/transactions (Stage 2B)."""

from __future__ import annotations

import json
import pathlib
import tempfile
import unittest

import jsonschema

from stratum_api.database import apply_migrations, connect
from stratum_api.database.repositories.read_queries import ReadQueryRepository
from stratum_api.routes.v1.read_api import ReadAPIRouter

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
TX_SCHEMA = json.loads(
    (REPO_ROOT / "contracts" / "schemas" / "v1" / "domain" / "transaction.schema.json").read_text(
        encoding="utf-8"
    )
)


class TransactionsAPITests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.conn = connect(str(pathlib.Path(self._tmp.name) / "tx_api.db"))
        apply_migrations(self.conn)
        self.conn.execute("INSERT INTO datasets VALUES ('ds1', '2017-01-01T00:00:00Z')")
        self.conn.execute("INSERT INTO datasets VALUES ('ds2', '2017-01-01T00:00:00Z')")
        self.conn.execute(
            "INSERT INTO snapshots VALUES ('ds1', 's1', '2017-01-01T00:00:00Z', 'USD')"
        )
        self.conn.execute(
            "INSERT INTO snapshots VALUES ('ds2', 's2', '2017-01-01T00:00:00Z', 'USD')"
        )
        self.conn.executemany(
            """
            INSERT INTO transactions
                (dataset_id, transaction_id, source_account_id, destination_account_id,
                 amount_minor, currency, timestamp, channel, schema_version)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, '1.0.0')
            """,
            [
                ("ds1", "tx-1", "A", "B", 100, "USD", "2017-01-01T00:00:00Z", None),
                ("ds1", "tx-2", "B", "B", 200, "USD", "2017-01-01T00:00:00Z", "wire"),
                ("ds1", "tx-3", "C", "A", 300, "USD", "2017-01-02T00:00:00Z", None),
            ],
        )
        self.conn.commit()
        self.router = ReadAPIRouter(ReadQueryRepository(self.conn))

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_tied_timestamp_pagination_and_schema(self) -> None:
        s1, b1 = self.router.dispatch("GET", "/api/v1/transactions", {"dataset_id": "ds1", "limit": "2"})
        self.assertEqual(s1, 200)
        self.assertEqual([i["transaction_id"] for i in b1["items"]], ["tx-1", "tx-2"])
        self.assertNotIn("channel", b1["items"][0])
        self.assertEqual(b1["items"][1]["channel"], "wire")
        for item in b1["items"]:
            jsonschema.validate(item, TX_SCHEMA)
        self.assertIsNotNone(b1["next_cursor"])

        s2, b2 = self.router.dispatch(
            "GET",
            "/api/v1/transactions",
            {"dataset_id": "ds1", "limit": "2", "cursor": b1["next_cursor"]},
        )
        self.assertEqual(s2, 200)
        self.assertEqual([i["transaction_id"] for i in b2["items"]], ["tx-3"])
        self.assertIsNone(b2["next_cursor"])

    def test_dataset_and_snapshot_validation(self) -> None:
        st, body = self.router.dispatch("GET", "/api/v1/transactions", {})
        self.assertEqual(st, 400)
        self.assertEqual(body["code"], "invalid_request")

        st, _ = self.router.dispatch("GET", "/api/v1/transactions", {"dataset_id": "missing"})
        self.assertEqual(st, 404)

        st, _ = self.router.dispatch(
            "GET", "/api/v1/transactions", {"dataset_id": "ds1", "snapshot_id": "s2"}
        )
        self.assertEqual(st, 404)

        st, body = self.router.dispatch(
            "GET", "/api/v1/transactions", {"dataset_id": "ds1", "snapshot_id": "s1"}
        )
        self.assertEqual(st, 200)
        self.assertEqual([i["transaction_id"] for i in body["items"]], ["tx-1", "tx-2"])

    def test_account_union_and_self_transfer_dedup(self) -> None:
        st, body = self.router.dispatch(
            "GET", "/api/v1/transactions", {"dataset_id": "ds1", "account_id": "B"}
        )
        self.assertEqual(st, 200)
        self.assertEqual([i["transaction_id"] for i in body["items"]], ["tx-1", "tx-2"])

    def test_invalid_and_mismatched_cursor(self) -> None:
        st, body = self.router.dispatch(
            "GET", "/api/v1/transactions", {"dataset_id": "ds1", "cursor": "not-valid"}
        )
        self.assertEqual(st, 400)
        self.assertEqual(body["code"], "invalid_cursor")

        _, page1 = self.router.dispatch(
            "GET", "/api/v1/transactions", {"dataset_id": "ds1", "limit": "1"}
        )
        st, body = self.router.dispatch(
            "GET",
            "/api/v1/transactions",
            {"dataset_id": "ds1", "account_id": "A", "cursor": page1["next_cursor"]},
        )
        self.assertEqual(st, 400)
        self.assertEqual(body["code"], "invalid_cursor")

    def test_empty_result(self) -> None:
        st, body = self.router.dispatch("GET", "/api/v1/transactions", {"dataset_id": "ds2"})
        self.assertEqual(st, 200)
        self.assertEqual(body["items"], [])
        self.assertIsNone(body["next_cursor"])

    def test_list_snapshot_transactions_isolation_and_legacy_exclusion(self) -> None:
        with self.conn:
            self.conn.execute("INSERT OR IGNORE INTO datasets (dataset_id, created_at) VALUES ('sim-live-demo', '2026-01-01T00:00:00Z')")
            # Snapshot A transactions (one after cutoff)
            self.conn.execute(
                "INSERT INTO transactions (dataset_id, snapshot_id, transaction_id, source_account_id, destination_account_id, amount_minor, currency, timestamp, channel, schema_version) "
                "VALUES ('sim-live-demo', 'snap-a', 'snap-a-tx-1', 'A', 'B', 100, 'USD', '2026-01-21T00:01:00Z', 'sim', '1.0.0')"
            )
            self.conn.execute(
                "INSERT INTO transactions (dataset_id, snapshot_id, transaction_id, source_account_id, destination_account_id, amount_minor, currency, timestamp, channel, schema_version) "
                "VALUES ('sim-live-demo', 'snap-a', 'snap-a-tx-2', 'B', 'C', 200, 'USD', '2026-01-21T00:05:00Z', 'sim', '1.0.0')"
            )
            # Snapshot B transaction
            self.conn.execute(
                "INSERT INTO transactions (dataset_id, snapshot_id, transaction_id, source_account_id, destination_account_id, amount_minor, currency, timestamp, channel, schema_version) "
                "VALUES ('sim-live-demo', 'snap-b', 'snap-b-tx-1', 'X', 'Y', 300, 'USD', '2026-01-21T00:01:00Z', 'sim', '1.0.0')"
            )
            # Legacy NULL snapshot_id transaction
            self.conn.execute(
                "INSERT INTO transactions (dataset_id, snapshot_id, transaction_id, source_account_id, destination_account_id, amount_minor, currency, timestamp, channel, schema_version) "
                "VALUES ('sim-live-demo', NULL, 'legacy-tx-1', 'L1', 'L2', 400, 'USD', '2026-01-21T00:00:00Z', 'sim', '1.0.0')"
            )

        rows_a = self.router._repo.list_snapshot_transactions(
            dataset_id="sim-live-demo", snapshot_id="snap-a", as_of="2026-01-21T00:03:00Z"
        )
        rows_b = self.router._repo.list_snapshot_transactions(
            dataset_id="sim-live-demo", snapshot_id="snap-b", as_of="2026-01-21T00:03:00Z"
        )
        self.assertEqual([r["transaction_id"] for r in rows_a], ["snap-a-tx-1"])
        self.assertEqual(rows_a[0]["snapshot_id"], "snap-a")
        self.assertEqual([r["transaction_id"] for r in rows_b], ["snap-b-tx-1"])
        self.assertEqual(rows_b[0]["snapshot_id"], "snap-b")


if __name__ == "__main__":
    unittest.main()
