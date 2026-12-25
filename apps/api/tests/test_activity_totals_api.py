"""Tests for GET /api/v1/activity/totals (Phase 3.2B)."""

from __future__ import annotations

import pathlib
import tempfile
import unittest

from stratum_api.database import apply_migrations, connect
from stratum_api.database.repositories.read_queries import ReadQueryRepository
from stratum_api.routes.v1.read_api import ReadAPIRouter


class ActivityTotalsAPITests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.conn = connect(str(pathlib.Path(self._tmp.name) / "totals.db"))
        apply_migrations(self.conn)
        self.conn.execute("INSERT INTO datasets VALUES ('ds1', '2017-01-01T00:00:00Z')")
        self.conn.execute("INSERT INTO datasets VALUES ('ds-empty', '2017-01-01T00:00:00Z')")
        self.conn.execute(
            "INSERT INTO snapshots VALUES ('ds1', 's1', '2017-01-01T00:00:00Z', 'USD')"
        )
        self.conn.executemany(
            """
            INSERT INTO transactions
                (dataset_id, transaction_id, source_account_id, destination_account_id,
                 amount_minor, currency, timestamp, channel, schema_version)
            VALUES (?, ?, ?, ?, ?, ?, ?, NULL, '1.0.0')
            """,
            [
                ("ds1", "tx-1", "A", "B", 100, "USD", "2017-01-01T00:00:00Z"),
                ("ds1", "tx-2", "B", "C", 250, "EUR", "2017-01-01T00:00:00Z"),
                ("ds1", "tx-3", "C", "A", 400, "USD", "2017-01-02T00:00:00Z"),
            ],
        )
        self.conn.commit()
        self.router = ReadAPIRouter(ReadQueryRepository(self.conn))

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_multi_currency_and_snapshot_cutoff(self) -> None:
        st, body = self.router.dispatch("GET", "/api/v1/activity/totals", {"dataset_id": "ds1"})
        self.assertEqual(st, 200)
        self.assertEqual(
            body["items"],
            [
                {
                    "currency": "EUR",
                    "transaction_count": 1,
                    "total_amount_minor": 250,
                    "min_timestamp": "2017-01-01T00:00:00Z",
                    "max_timestamp": "2017-01-01T00:00:00Z",
                },
                {
                    "currency": "USD",
                    "transaction_count": 2,
                    "total_amount_minor": 500,
                    "min_timestamp": "2017-01-01T00:00:00Z",
                    "max_timestamp": "2017-01-02T00:00:00Z",
                },
            ],
        )

        st, body = self.router.dispatch(
            "GET", "/api/v1/activity/totals", {"dataset_id": "ds1", "snapshot_id": "s1"}
        )
        self.assertEqual(st, 200)
        by_cur = {i["currency"]: i for i in body["items"]}
        self.assertEqual(by_cur["USD"]["transaction_count"], 1)
        self.assertEqual(by_cur["USD"]["total_amount_minor"], 100)

    def test_empty_missing_and_unknown(self) -> None:
        st, body = self.router.dispatch("GET", "/api/v1/activity/totals", {"dataset_id": "ds-empty"})
        self.assertEqual(st, 200)
        self.assertEqual(body["items"], [])

        st, body = self.router.dispatch("GET", "/api/v1/activity/totals", {})
        self.assertEqual(st, 400)
        self.assertEqual(body["code"], "invalid_request")

        st, _ = self.router.dispatch("GET", "/api/v1/activity/totals", {"dataset_id": "missing"})
        self.assertEqual(st, 404)

        st, _ = self.router.dispatch(
            "GET", "/api/v1/activity/totals", {"dataset_id": "ds1", "snapshot_id": "missing"}
        )
        self.assertEqual(st, 404)


if __name__ == "__main__":
    unittest.main()
