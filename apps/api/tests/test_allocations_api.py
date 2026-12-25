"""Tests for GET /api/v1/allocations (Phase 3.2A)."""

from __future__ import annotations

import json
import pathlib
import tempfile
import unittest

from stratum_api.database import apply_migrations, connect
from stratum_api.database.repositories.read_queries import ReadQueryRepository
from stratum_api.routes.v1.read_api import ReadAPIRouter


class AllocationsAPITests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.conn = connect(str(pathlib.Path(self._tmp.name) / "alloc.db"))
        apply_migrations(self.conn)
        self.conn.execute("INSERT INTO datasets VALUES ('ds1', '2017-01-01T00:00:00Z')")
        self.conn.execute(
            "INSERT INTO snapshots VALUES ('ds1', 's1', '2017-02-11T00:00:00Z', 'USD')"
        )
        self.conn.execute(
            "INSERT INTO investigation_runs VALUES ('r1', 'ds1', 's1', 'USD', 'completed', '2017-02-11T00:00:00Z')"
        )
        self.conn.execute(
            "INSERT INTO investigation_runs VALUES ('r-empty', 'ds1', 's1', 'USD', 'completed', '2017-02-11T00:00:00Z')"
        )
        self.conn.executemany(
            """
            INSERT INTO afce_allocations
                (dataset_id, snapshot_id, run_id, currency, allocation_id,
                 transaction_id, observed_minor, attributed_minor, allocation_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("ds1", "s1", "r1", "USD", "AL-1", "tx-1", 1000, 800, json.dumps({"allocation_id": "AL-1"})),
                ("ds1", "s1", "r1", "USD", "AL-2", "tx-2", 500, 500, json.dumps({"allocation_id": "AL-2"})),
                ("ds1", "s1", "r1", "EUR", "AL-3", "tx-3", 200, 150, json.dumps({"allocation_id": "AL-3"})),
            ],
        )
        self.conn.commit()
        self.router = ReadAPIRouter(ReadQueryRepository(self.conn))

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_pagination_and_fields(self) -> None:
        s1, b1 = self.router.dispatch("GET", "/api/v1/allocations", {"run_id": "r1", "limit": "2"})
        self.assertEqual(s1, 200)
        self.assertEqual([i["allocation_id"] for i in b1["items"]], ["AL-1", "AL-2"])
        self.assertEqual(b1["items"][0]["observed_minor"], 1000)
        self.assertEqual(b1["items"][0]["attributed_minor"], 800)
        self.assertIsNotNone(b1["next_cursor"])

        s2, b2 = self.router.dispatch(
            "GET", "/api/v1/allocations", {"run_id": "r1", "limit": "2", "cursor": b1["next_cursor"]}
        )
        self.assertEqual(s2, 200)
        self.assertEqual([i["allocation_id"] for i in b2["items"]], ["AL-3"])
        self.assertEqual(b2["items"][0]["currency"], "EUR")
        self.assertIsNone(b2["next_cursor"])

    def test_empty_missing_unknown_and_invalid_cursor(self) -> None:
        s, b = self.router.dispatch("GET", "/api/v1/allocations", {"run_id": "r-empty"})
        self.assertEqual(s, 200)
        self.assertEqual(b["items"], [])
        self.assertIsNone(b["next_cursor"])

        s, b = self.router.dispatch("GET", "/api/v1/allocations", {})
        self.assertEqual(s, 400)
        self.assertEqual(b["code"], "invalid_request")

        s, b = self.router.dispatch("GET", "/api/v1/allocations", {"run_id": "missing"})
        self.assertEqual(s, 404)
        self.assertEqual(b["code"], "not_found")

        s, b = self.router.dispatch(
            "GET", "/api/v1/allocations", {"run_id": "r1", "cursor": "bad"}
        )
        self.assertEqual(s, 400)
        self.assertEqual(b["code"], "invalid_cursor")


if __name__ == "__main__":
    unittest.main()
