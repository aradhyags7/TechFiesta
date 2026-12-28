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

    def test_simulation_scenario_and_numeric_validation(self) -> None:
        hdrs = {"x-test-reviewer-id": "rev-1"}
        # Unknown scenario -> 400
        st, _ = self.router.create_run(
            body={"dataset_id": "sim-live-demo", "scenario_id": "bogus-scenario", "event_count": 10},
            headers=hdrs,
        )
        self.assertEqual(st, 400)

        # Negative seed -> 400
        st, _ = self.router.create_run(
            body={"dataset_id": "sim-live-demo", "seed": -1},
            headers=hdrs,
        )
        self.assertEqual(st, 400)

        # Boolean seed / event_count -> 400
        for bad in ({"seed": True}, {"event_count": False}):
            st, _ = self.router.create_run(body={"dataset_id": "sim-live-demo", **bad}, headers=hdrs)
            self.assertEqual(st, 400)

        # Confirmed per-scenario minimums
        mins = {
            "fan-in": 3,
            "fan-out": 3,
            "circular-network": 3,
            "merchant-exposure": 3,
            "multi-layer-chain": 4,
            "gather-scatter": 5,
            "connected-networks": 5,
            "scatter-gather": 6,
            "gradual-emergence": 9,
        }
        for scenario, min_count in mins.items():
            st_low, _ = self.router.create_run(
                body={"dataset_id": "sim-live-demo", "scenario_id": scenario, "event_count": min_count - 1},
                headers=hdrs,
            )
            self.assertEqual(st_low, 400, f"{scenario} should reject event_count={min_count - 1}")
            st_ok, _ = self.router.create_run(
                body={"dataset_id": "sim-live-demo", "scenario_id": scenario, "event_count": min_count},
                headers=hdrs,
            )
            self.assertEqual(st_ok, 202, f"{scenario} should accept event_count={min_count}")

        # Idempotency conflict when scenario_id/event_count changes
        st1, _ = self.router.create_run(
            body={"dataset_id": "sim-live-demo", "scenario_id": "fan-in", "event_count": 5, "seed": 1, "idempotency_key": "sim-val-k1"},
            headers=hdrs,
        )
        self.assertEqual(st1, 202)
        st_conflict, body_conflict = self.router.create_run(
            body={"dataset_id": "sim-live-demo", "scenario_id": "fan-out", "event_count": 5, "seed": 1, "idempotency_key": "sim-val-k1"},
            headers=hdrs,
        )
        self.assertEqual(st_conflict, 409)
        self.assertEqual(body_conflict["code"], "conflict")

    def test_completed_simulation_includes_exact_per_run_result(self) -> None:
        import json

        hdrs = {"x-test-reviewer-id": "rev-1"}
        _, r1 = self.router.create_run(
            body={"dataset_id": "sim-live-demo", "scenario_id": "fan-in", "event_count": 5, "seed": 1},
            headers=hdrs,
        )
        _, r2 = self.router.create_run(
            body={"dataset_id": "sim-live-demo", "scenario_id": "fan-out", "event_count": 7, "seed": 2},
            headers=hdrs,
        )
        # Queued omits both result and error
        q1 = self.router.get_run(run_id=r1["run_id"])[1]
        self.assertNotIn("result", q1)
        self.assertNotIn("error", q1)

        with self.conn:
            self.conn.execute("UPDATE worker_jobs SET state = 'succeeded' WHERE job_id = ?", (r1["run_id"],))
            self.conn.execute(
                "INSERT INTO worker_results (result_ref, job_id, run_id, dataset_id, dataset_version, snapshot_id, result_json, created_at) "
                "VALUES (?, ?, ?, ?, 'v1', ?, ?, '2026-12-28T00:00:00Z')",
                (
                    f"sqlite://runs/{r1['run_id']}",
                    r1["run_id"],
                    r1["run_id"],
                    r1["dataset_id"],
                    r1["snapshot_id"],
                    json.dumps({"execution_metadata": {"persisted_transaction_count": 5}}),
                ),
            )
            # r2 succeeded WITHOUT count metadata -> must not fabricate result
            self.conn.execute("UPDATE worker_jobs SET state = 'succeeded' WHERE job_id = ?", (r2["run_id"],))

        res1 = self.router.get_run(run_id=r1["run_id"])[1]
        self.assertEqual(res1["status"], "completed")
        self.assertEqual(
            set(res1["result"].keys()),
            {"schema_version", "scenario_id", "dataset_id", "event_count", "synthetic"},
        )
        self.assertEqual(res1["result"]["schema_version"], "1.0.0")
        self.assertEqual(res1["result"]["scenario_id"], "fan-in")
        self.assertEqual(res1["result"]["dataset_id"], "sim-live-demo")
        self.assertEqual(res1["result"]["event_count"], 5)
        self.assertTrue(res1["result"]["synthetic"])
        self.assertEqual(res1["configuration"]["seed"], 1)
        self.assertEqual(res1["configuration"]["requested_event_count"], 5)
        self.assertEqual(res1["configuration"]["currency"], "USD")
        self.assertNotIn("error", res1)

        res2 = self.router.get_run(run_id=r2["run_id"])[1]
        self.assertEqual(res2["status"], "completed")
        self.assertNotIn("result", res2)
        self.assertNotIn("configuration", res2)

    def test_twelve_and_twenty_event_runs_share_dataset_without_collision(self) -> None:
        from stratum_api.database.repositories.read_queries import ReadQueryRepository
        from stratum_worker.pipeline.simulation_loader import SimulationDatasetLoader

        loader = SimulationDatasetLoader(scenario_id="fan-in", seed=10, account_count=10, event_count=12)
        s12 = loader.load(dataset_id="sim-live-demo", dataset_version="v1", snapshot_id="snap-12", event_count=12)
        s20 = loader.load(dataset_id="sim-live-demo", dataset_version="v1", snapshot_id="snap-20", event_count=20)

        with self.conn:
            self.conn.execute("INSERT OR IGNORE INTO datasets (dataset_id, created_at) VALUES ('sim-live-demo', '2026-01-01T00:00:00Z')")
            for snap in (s12, s20):
                for tx in snap.payload["batch"]:
                    self.conn.execute(
                        "INSERT OR IGNORE INTO transactions "
                        "(dataset_id, snapshot_id, transaction_id, source_account_id, destination_account_id, "
                        "amount_minor, currency, timestamp, channel, schema_version) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '1.0.0')",
                        (
                            tx["dataset_id"],
                            snap.snapshot_id,
                            tx["transaction_id"],
                            tx["source_account_id"],
                            tx["destination_account_id"],
                            tx["amount_minor"],
                            tx["currency"],
                            tx["timestamp"],
                            tx.get("channel") or "sim",
                        ),
                    )

        total = self.conn.execute(
            "SELECT COUNT(*) FROM transactions WHERE dataset_id = 'sim-live-demo'"
        ).fetchone()[0]
        self.assertEqual(total, 32)

        repo = ReadQueryRepository(self.conn)
        r12 = repo.list_snapshot_transactions(dataset_id="sim-live-demo", snapshot_id="snap-12", as_of="2099-01-01T00:00:00Z")
        r20 = repo.list_snapshot_transactions(dataset_id="sim-live-demo", snapshot_id="snap-20", as_of="2099-01-01T00:00:00Z")
        self.assertEqual(len(r12), 12)
        self.assertEqual(len(r20), 20)
        ids12 = {r["transaction_id"] for r in r12}
        ids20 = {r["transaction_id"] for r in r20}
        self.assertTrue(ids12.isdisjoint(ids20))


if __name__ == "__main__":
    unittest.main()
