"""Tests for accounts, account details, and counterparties APIs (Phase 3.2C)."""

from __future__ import annotations

import pathlib
import tempfile
import unittest

from stratum_api.database import apply_migrations, connect
from stratum_api.database.repositories.read_queries import ReadQueryRepository
from stratum_api.routes.v1.read_api import ReadAPIRouter


class AccountsAPITests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.conn = connect(str(pathlib.Path(self._tmp.name) / "acct.db"))
        apply_migrations(self.conn)
        self.conn.execute("INSERT INTO datasets VALUES ('ds1', '2017-01-01T00:00:00Z')")
        self.conn.execute("INSERT INTO snapshots VALUES ('ds1', 's1', '2017-01-01T00:00:00Z', 'USD')")
        self.conn.execute("INSERT INTO snapshots VALUES ('ds1', 's2', '2017-01-02T00:00:00Z', 'USD')")
        self.conn.executemany(
            """
            INSERT INTO transactions
                (dataset_id, transaction_id, source_account_id, destination_account_id,
                 amount_minor, currency, timestamp, channel, schema_version)
            VALUES (?, ?, ?, ?, ?, ?, ?, NULL, '1.0.0')
            """,
            [
                ("ds1", "tx-1", "A", "B", 100, "USD", "2017-01-01T00:00:00Z"),
                ("ds1", "tx-2", "B", "A", 40, "EUR", "2017-01-01T00:00:00Z"),
                ("ds1", "tx-3", "A", "C", 200, "USD", "2017-01-02T00:00:00Z"),
            ],
        )
        self.conn.commit()
        self.router = ReadAPIRouter(ReadQueryRepository(self.conn))

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_list_accounts_pagination_and_cutoff(self) -> None:
        s1, b1 = self.router.dispatch("GET", "/api/v1/accounts", {"dataset_id": "ds1", "snapshot_id": "s1", "limit": "1"})
        self.assertEqual(s1, 200)
        self.assertEqual([i["account_id"] for i in b1["items"]], ["A"])
        self.assertEqual(b1["next_cursor"], "A")

        s2, b2 = self.router.dispatch("GET", "/api/v1/accounts", {"dataset_id": "ds1", "snapshot_id": "s1", "limit": "5", "cursor": "A"})
        self.assertEqual(s2, 200)
        self.assertEqual([i["account_id"] for i in b2["items"]], ["B"])
        self.assertIsNone(b2["next_cursor"])

    def test_account_detail_and_missing(self) -> None:
        s, b = self.router.dispatch("GET", "/api/v1/accounts/A", {"dataset_id": "ds1", "snapshot_id": "s1"})
        self.assertEqual(s, 200)
        self.assertIsNone(b["risk_score"])
        self.assertIsNone(b["account_role"])
        by_cur = {x["currency"]: x for x in b["activity_by_currency"]}
        self.assertEqual(by_cur["USD"]["outgoing_amount_minor"], 100)
        self.assertEqual(by_cur["EUR"]["incoming_amount_minor"], 40)

        # C only appears in s2, not s1.
        s, _ = self.router.dispatch("GET", "/api/v1/accounts/C", {"dataset_id": "ds1", "snapshot_id": "s1"})
        self.assertEqual(s, 404)

    def test_counterparties(self) -> None:
        s, b = self.router.dispatch("GET", "/api/v1/accounts/A/counterparties", {"dataset_id": "ds1", "snapshot_id": "s1"})
        self.assertEqual(s, 200)
        self.assertEqual(len(b["items"]), 2)
        by_cur = {x["currency"]: x for x in b["items"]}
        self.assertEqual(by_cur["USD"]["outgoing_count"], 1)
        self.assertEqual(by_cur["EUR"]["incoming_count"], 1)


if __name__ == "__main__":
    unittest.main()
