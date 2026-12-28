"""Tests for H-010 POST/GET /api/v1/cases/{case_id}/bystander-reviews."""

from __future__ import annotations

from io import BytesIO
import json
import pathlib
import tempfile
import unittest

from stratum_api.app import create_wsgi_app
from stratum_api.database.connection import apply_migrations, connect
from stratum_api.middleware.auth import TestAuthProvider


class BystanderReviewsAPITests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.conn = connect(str(pathlib.Path(self._tmp.name) / "bystander.db"))
        apply_migrations(self.conn)
        self.auth = TestAuthProvider()
        self.app = create_wsgi_app(self.conn, self.auth)
        self.hdrs = {"x-test-reviewer-id": "rev-alice"}
        with self.conn:
            self.conn.execute("INSERT INTO datasets (dataset_id, created_at) VALUES ('ds-1', '2026-01-01T00:00:00Z')")
            self.conn.execute("INSERT INTO snapshots (dataset_id, snapshot_id, as_of, currency) VALUES ('ds-1', 'snap-1', '2026-01-02T00:00:00Z', 'USD')")
            self.conn.execute("INSERT INTO investigation_runs (run_id, dataset_id, snapshot_id, currency, status, created_at) VALUES ('run-1', 'ds-1', 'snap-1', 'USD', 'completed', '2026-01-02T00:00:00Z')")
            self.conn.execute("INSERT INTO cases (case_id, dataset_id, status, current_run_id, ring_ids_json, evidence_ids_json, created_at) VALUES ('case-1', 'ds-1', 'open', 'run-1', '[]', '[]', '2026-01-02T00:00:00Z')")
            self.conn.execute("INSERT INTO case_runs (case_id, run_id, is_current, linked_at) VALUES ('case-1', 'run-1', 1, '2026-01-02T00:00:00Z')")
            self.conn.execute(
                "INSERT INTO bystander_assessments (dataset_id, snapshot_id, run_id, currency, account_id, evidence_ids_json, exposure_minor, review_required) "
                "VALUES ('ds-1', 'snap-1', 'run-1', 'USD', 'acct-m', '[]', 1000, 1)"
            )

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def _call(self, method: str, path: str, query: str = "", headers: dict[str, str] | None = None, body: dict | None = None) -> tuple[int, dict]:
        raw = json.dumps(body).encode("utf-8") if body is not None else b""
        env = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "QUERY_STRING": query,
            "CONTENT_LENGTH": str(len(raw)),
            "wsgi.input": BytesIO(raw),
        }
        for k, v in (headers or {}).items():
            env["HTTP_" + k.upper().replace("-", "_")] = v
        captured: list[str] = []
        chunks = b"".join(self.app(env, lambda status, _h: captured.append(status)))
        return int(captured[0].split()[0]), json.loads(chunks.decode("utf-8"))

    def test_post_all_decisions_preserves_history_and_server_fields(self) -> None:
        for decision in ("bystander_confirmed", "involvement_suspected", "needs_more_evidence"):
            st, body = self._call(
                "POST",
                "/api/v1/cases/case-1/bystander-reviews",
                headers=self.hdrs,
                body={
                    "run_id": "run-1",
                    "account_id": "acct-m",
                    "decision": decision,
                    "reviewer_id": "spoofed",
                    "reviewed_at": "1999-01-01T00:00:00Z",
                },
            )
            self.assertEqual(st, 201)
            self.assertEqual(
                set(body.keys()),
                {"schema_version", "review_id", "case_id", "run_id", "account_id", "decision", "reviewer_id", "reviewed_at"},
            )
            self.assertEqual(body["reviewer_id"], "rev-alice")
            self.assertNotEqual(body["reviewed_at"], "1999-01-01T00:00:00Z")

        st_get, listed = self._call(
            "GET", "/api/v1/cases/case-1/bystander-reviews", query="run_id=run-1", headers=self.hdrs
        )
        self.assertEqual(st_get, 200)
        self.assertEqual(len(listed["items"]), 3)
        self.assertEqual(listed["items"][0]["decision"], "needs_more_evidence")

        # Case status remains unchanged ('open')
        case_status = self.conn.execute("SELECT status FROM cases WHERE case_id = 'case-1'").fetchone()[0]
        self.assertEqual(case_status, "open")

    def test_validation_404_and_auth(self) -> None:
        st_unauth, _ = self._call(
            "POST",
            "/api/v1/cases/case-1/bystander-reviews",
            body={"run_id": "run-1", "account_id": "acct-m", "decision": "bystander_confirmed"},
        )
        self.assertEqual(st_unauth, 401)

        st_bad, _ = self._call(
            "POST",
            "/api/v1/cases/case-1/bystander-reviews",
            headers=self.hdrs,
            body={"run_id": "run-1", "account_id": "acct-m", "decision": "approve"},
        )
        self.assertEqual(st_bad, 400)

        st_no_run, _ = self._call(
            "POST",
            "/api/v1/cases/case-1/bystander-reviews",
            headers=self.hdrs,
            body={"run_id": "run-other", "account_id": "acct-m", "decision": "bystander_confirmed"},
        )
        self.assertEqual(st_no_run, 404)

        st_no_acct, _ = self._call(
            "POST",
            "/api/v1/cases/case-1/bystander-reviews",
            headers=self.hdrs,
            body={"run_id": "run-1", "account_id": "acct-missing", "decision": "bystander_confirmed"},
        )
        self.assertEqual(st_no_acct, 404)


if __name__ == "__main__":
    unittest.main()
