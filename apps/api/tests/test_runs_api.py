"""Tests for POST /api/v1/runs and GET /api/v1/runs/{run_id} (Phase 4.2)."""

from __future__ import annotations

import pathlib
import tempfile
import unittest

from stratum_api.database import apply_migrations, connect
from stratum_api.middleware.auth import TestAuthProvider
from stratum_api.routes.v1.runs_api import RunsAPIRouter


class RunsAPITests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.conn = connect(str(pathlib.Path(self._tmp.name) / "runs.db"))
        apply_migrations(self.conn)
        self.auth = TestAuthProvider()
        self.router = RunsAPIRouter(self.conn, self.auth)
        self.hdrs = {"x-test-reviewer-id": "rev-test"}

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_create_unique_runs_and_status(self) -> None:
        s1, b1 = self.router.create_run(body={"dataset_id": "amlsim-24k", "seed": 1}, headers=self.hdrs)
        s2, b2 = self.router.create_run(body={"dataset_id": "amlsim-24k", "seed": 2}, headers=self.hdrs)
        self.assertEqual((s1, s2), (202, 202))
        self.assertNotEqual(b1["run_id"], b2["run_id"])
        self.assertNotEqual(b1["snapshot_id"], b2["snapshot_id"])
        self.assertNotEqual(b1["case_id"], b2["case_id"])
        self.assertEqual(b1["status"], "queued")

        sg, bg = self.router.get_run(run_id=b1["run_id"])
        self.assertEqual(sg, 200)
        self.assertEqual(bg["case_id"], b1["case_id"])
        self.assertEqual(bg["status"], "queued")

        import json
        raw_req = self.conn.execute(
            "SELECT request_json FROM worker_jobs WHERE job_id = ?", (b1["run_id"],)
        ).fetchone()[0]
        parsed_req = json.loads(raw_req)
        self.assertEqual(parsed_req["schema_version"], "1.0.0")
        self.assertEqual(parsed_req["job_id"], b1["run_id"])
        self.assertEqual(parsed_req["dataset_id"], "amlsim-24k")
        self.assertEqual(parsed_req["dataset_version"], "v1")
        self.assertEqual(parsed_req["snapshot_id"], b1["snapshot_id"])
        self.assertEqual(parsed_req["configuration"]["run_id"], b1["run_id"])
        self.assertEqual(parsed_req["configuration"]["case_id"], b1["case_id"])

    def test_idempotency_and_conflict(self) -> None:
        body = {"dataset_id": "amlsim-24k", "seed": 7, "idempotency_key": "k-1"}
        s1, b1 = self.router.create_run(body=body, headers=self.hdrs)
        s2, b2 = self.router.create_run(body=body, headers=self.hdrs)
        self.assertEqual((s1, s2), (202, 202))
        self.assertEqual(b1["run_id"], b2["run_id"])

        sc, bc = self.router.create_run(
            body={"dataset_id": "amlsim-24k", "seed": 8, "idempotency_key": "k-1"},
            headers=self.hdrs,
        )
        self.assertEqual(sc, 409)
        self.assertEqual(bc["code"], "conflict")

    def test_auth_validation_and_not_found(self) -> None:
        su, _ = self.router.create_run(body={"dataset_id": "ds"}, headers={})
        self.assertEqual(su, 401)
        sb, _ = self.router.create_run(body={}, headers=self.hdrs)
        self.assertEqual(sb, 400)
        sn, _ = self.router.get_run(run_id="missing")
        self.assertEqual(sn, 404)


    def test_run_and_simulation_status_require_auth(self) -> None:
        from io import BytesIO
        import json
        from stratum_api.app import create_wsgi_app

        wsgi_app = create_wsgi_app(self.conn, self.auth)

        def call(method: str, path: str, headers: dict[str, str] | None = None, body: bytes = b"") -> tuple[str, dict]:
            env = {
                "REQUEST_METHOD": method,
                "PATH_INFO": path,
                "QUERY_STRING": "",
                "CONTENT_LENGTH": str(len(body)),
                "wsgi.input": BytesIO(body),
            }
            for k, v in (headers or {}).items():
                env["HTTP_" + k.upper().replace("-", "_")] = v
            captured: list[str] = []
            def start_response(status: str, _hdrs: list) -> None:
                captured.append(status)
            chunks = b"".join(wsgi_app(env, start_response))
            return captured[0], json.loads(chunks.decode("utf-8"))

        status, created = call(
            "POST",
            "/api/v1/runs",
            headers={"x-test-reviewer-id": "rev-1"},
            body=json.dumps({"dataset_id": "sim-live-demo", "seed": 7}).encode("utf-8"),
        )
        self.assertTrue(status.startswith("202"))
        run_id = created["run_id"]

        for prefix in ("runs", "simulations"):
            st_unauth, body_unauth = call("GET", f"/api/v1/{prefix}/{run_id}")
            self.assertTrue(st_unauth.startswith("401"))
            self.assertEqual(body_unauth["code"], "unauthorized")

            st_ok, body_ok = call(
                "GET", f"/api/v1/{prefix}/{run_id}", headers={"x-test-reviewer-id": "rev-1"}
            )
            self.assertTrue(st_ok.startswith("200"))
            self.assertEqual(body_ok["run_id"], run_id)

            st_missing, body_missing = call(
                "GET", f"/api/v1/{prefix}/run-does-not-exist", headers={"x-test-reviewer-id": "rev-1"}
            )
            self.assertTrue(st_missing.startswith("404"))
            self.assertEqual(body_missing["code"], "not_found")

    def test_failed_run_exposes_structured_error_without_traceback(self) -> None:
        _, created = self.router.create_run(
            body={"dataset_id": "sim-live-demo", "seed": 11},
            headers={"x-test-reviewer-id": "rev-1"},
        )
        run_id = created["run_id"]
        self.assertNotIn("error", self.router.get_run(run_id=run_id)[1])

        with self.conn:
            self.conn.execute(
                "UPDATE worker_jobs SET state = 'failed', error_message = ? WHERE job_id = ?",
                ("Traceback (most recent call last):\n  File \"secret.py\", line 1", run_id),
            )
        status, failed = self.router.get_run(run_id=run_id)
        self.assertEqual(status, 200)
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["error"]["schema_version"], "1.0.0")
        self.assertEqual(failed["error"]["code"], "run_failed")
        self.assertEqual(failed["error"]["message"], "The investigation run failed.")
        self.assertNotIn("secret.py", failed["error"]["message"])
        self.assertTrue(failed["error"]["request_id"].startswith("req-"))


if __name__ == "__main__":
    unittest.main()
