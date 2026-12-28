"""Tests for Shrikar handoff-gap routes (H-011, H-013, H-014, H-015, H-018 §1, H-019)."""

from __future__ import annotations

import io
import json
import pathlib
import tempfile
import unittest

from stratum_api.app import create_wsgi_app
from stratum_api.database import apply_migrations, connect
from stratum_api.middleware.auth import TestAuthProvider


def _call_wsgi(
    app,
    method: str,
    path: str,
    *,
    query: str = "",
    body: bytes = b"",
    headers: dict[str, str] | None = None,
) -> tuple[int, dict]:
    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": query,
        "CONTENT_LENGTH": str(len(body)),
        "wsgi.input": io.BytesIO(body),
    }
    for k, v in (headers or {}).items():
        environ["HTTP_" + k.upper().replace("-", "_")] = v
    captured: list[str] = []

    def start_response(status: str, _hdrs: list[tuple[str, str]]) -> None:
        captured.append(status)

    chunks = list(app(environ, start_response))
    code = int(captured[0].split(" ", 1)[0])
    return code, json.loads(b"".join(chunks).decode("utf-8"))


class HandoffGapsAPITests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = pathlib.Path(self._tmp.name) / "gaps.db"
        self.conn = connect(str(self.db_path))
        apply_migrations(self.conn)
        self.app = create_wsgi_app(self.conn, TestAuthProvider())
        self.hdrs = {"x-test-reviewer-id": "rev-gaps"}

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_error_bodies_always_include_request_id(self) -> None:
        s_unauth, b_unauth = _call_wsgi(self.app, "GET", "/api/v1/cases")
        self.assertEqual(s_unauth, 401)
        self.assertTrue(b_unauth.get("request_id"))

        s_bad_json, b_bad_json = _call_wsgi(
            self.app,
            "POST",
            "/api/v1/cases/CASE-1/feedback",
            body=b"{not-json",
            headers=self.hdrs,
        )
        self.assertEqual(s_bad_json, 400)
        self.assertTrue(b_bad_json.get("request_id"))

    def test_simulations_create_and_status(self) -> None:
        s_post, b_post = _call_wsgi(
            self.app,
            "POST",
            "/api/v1/simulations",
            body=json.dumps({"seed": 77}).encode("utf-8"),
            headers=self.hdrs,
        )
        self.assertEqual(s_post, 202)
        self.assertEqual(b_post["dataset_id"], "sim-live-demo")
        self.assertEqual(b_post["status"], "queued")

        s_get, b_get = _call_wsgi(
            self.app,
            "GET",
            f"/api/v1/simulations/{b_post['run_id']}",
            headers=self.hdrs,
        )
        self.assertEqual(s_get, 200)
        self.assertEqual(b_get["run_id"], b_post["run_id"])

    def test_telemetry_fingerprints_emergence_and_bystander_reasons(self) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO datasets (dataset_id, created_at) VALUES ('ds-1', '2026-01-01T00:00:00Z')"
            )
            self.conn.execute(
                "INSERT INTO snapshots (dataset_id, snapshot_id, as_of, currency) "
                "VALUES ('ds-1', 'snap-1', '2026-01-02T00:00:00Z', 'USD')"
            )
            self.conn.execute(
                "INSERT INTO investigation_runs (run_id, dataset_id, snapshot_id, currency, status, created_at) "
                "VALUES ('run-1', 'ds-1', 'snap-1', 'USD', 'completed', '2026-01-02T00:00:00Z')"
            )
            self.conn.execute(
                "INSERT INTO afce_results (run_id, dataset_id, snapshot_id, currency, "
                "allocation_ids_json, evidence_ids_json, budget_exhausted, lineage_ring_ids_json) "
                "VALUES ('run-1', 'ds-1', 'snap-1', 'USD', '[]', '[]', 0, '{}')"
            )
            self.conn.execute(
                "INSERT INTO search_metrics (run_id, dataset_id, snapshot_id, currency, explored, pruned, elapsed_ms) "
                "VALUES ('run-1', 'ds-1', 'snap-1', 'USD', 5, 1, 2)"
            )
            self.conn.execute(
                "INSERT INTO bystander_assessments (dataset_id, snapshot_id, run_id, currency, "
                "account_id, evidence_ids_json, exposure_minor, review_required) "
                "VALUES ('ds-1', 'snap-1', 'run-1', 'USD', 'acct-1', '[]', 1000, 1)"
            )
            self.conn.execute(
                "INSERT INTO bystander_reasons (dataset_id, snapshot_id, run_id, currency, "
                "account_id, outlook, reasons_json, uncertainties_json) "
                "VALUES ('ds-1', 'snap-1', 'run-1', 'USD', 'acct-1', 'review', "
                "'[{\"code\":\"exposure_present\"}]', '[]')"
            )
            self.conn.execute(
                "INSERT INTO fingerprints (dataset_id, snapshot_id, run_id, currency, ring_id, "
                "descriptor_version, vector_json, descriptors_json, budget_exhausted, as_of) "
                "VALUES ('ds-1', 'snap-1', 'run-1', 'USD', 'ring-1', 'genome-1', "
                "'[2, 1]', '[{\"name\":\"account_count\",\"unit\":\"count\",\"min\":0,\"max\":null}]', "
                "0, '2026-01-02T00:00:00Z')"
            )
            self.conn.execute(
                "INSERT INTO emergence_records (dataset_id, snapshot_id, run_id, currency, ring_id, "
                "first_seen_at, estimated_at, detected_at, snapshot_ids_json, details_json) "
                "VALUES ('ds-1', 'snap-1', 'run-1', 'USD', 'ring-1', '2026-01-02T00:00:00Z', "
                "'2026-01-01T12:00:00Z', '2026-01-02T00:00:00Z', '[\"snap-1\"]', '{\"role_count\":2}')"
            )
            self.conn.execute(
                "INSERT INTO emergence_records (dataset_id, snapshot_id, run_id, currency, ring_id, "
                "first_seen_at, snapshot_ids_json, details_json) "
                "VALUES ('ds-1', 'snap-1', 'run-1', 'USD', 'ring-legacy', '2026-01-02T00:00:00Z', "
                "'[\"snap-1\"]', '{\"role_count\":1}')"
            )

        s_fp, b_fp = _call_wsgi(self.app, "GET", "/api/v1/fingerprints", query="dataset_id=ds-1", headers=self.hdrs)
        self.assertEqual(s_fp, 200)
        self.assertEqual(len(b_fp["items"]), 1)
        self.assertEqual(b_fp["items"][0]["descriptor_version"], "genome-1")
        self.assertEqual(b_fp["items"][0]["vector"], [2, 1])

        s_em, b_em = _call_wsgi(self.app, "GET", "/api/v1/rings/ring-1/emergence", query="dataset_id=ds-1", headers=self.hdrs)
        self.assertEqual(s_em, 200)
        self.assertEqual(b_em["items"][0]["first_seen_at"], "2026-01-02T00:00:00Z")
        self.assertEqual(b_em["items"][0]["estimated_at"], "2026-01-01T12:00:00Z")
        self.assertEqual(b_em["items"][0]["detected_at"], "2026-01-02T00:00:00Z")

        s_leg, b_leg = _call_wsgi(self.app, "GET", "/api/v1/rings/ring-legacy/emergence", query="dataset_id=ds-1", headers=self.hdrs)
        self.assertEqual(s_leg, 200)
        self.assertEqual(b_leg["items"], [])

        s_an, b_an = _call_wsgi(self.app, "GET", "/api/v1/analysis/afce/run-1", headers=self.hdrs)
        self.assertEqual(s_an, 200)
        self.assertEqual(b_an["bystander_assessments"][0]["outlook"], "review")
        self.assertEqual(b_an["bystander_assessments"][0]["reasons"], [{"code": "exposure_present"}])

        s_tel, b_tel = _call_wsgi(self.app, "GET", "/api/v1/telemetry", headers=self.hdrs)
        self.assertEqual(s_tel, 200)
        self.assertEqual(b_tel["measured_by"], "stratum-api")
        self.assertIn("latency_ms_p50", b_tel)
        self.assertIn("latency_ms_p95", b_tel)

    def test_genome_descriptor_availability_round_trip_and_legacy_preservation(self) -> None:
        # A. 55-position Genome 1.1.0 record with null (unavailable), 0 (measured zero), and non-zero value
        vector_110 = [0.0] * 55
        vector_110[2] = 2.5
        descriptors_110 = [
            {"name": f"d{i}", "unit": "count", "min": 0, "max": None, "value": 0}
            for i in range(55)
        ]
        descriptors_110[0]["value"] = None  # unavailable
        descriptors_110[1]["value"] = 0     # measured zero
        descriptors_110[2]["value"] = 2.5   # non-zero measurement
        descriptors_110[2]["unit"] = "ratio"

        # B. Legacy Genome 1.0.0 record with metadata-only descriptors (no 'value' key)
        vector_100 = [0.0] * 55
        descriptors_100 = [
            {"name": f"d{i}", "unit": "count", "min": 0, "max": None}
            for i in range(55)
        ]

        with self.conn:
            self.conn.execute(
                "INSERT INTO fingerprints (dataset_id, snapshot_id, run_id, currency, ring_id, "
                "descriptor_version, vector_json, descriptors_json, budget_exhausted, as_of) "
                "VALUES ('ds-1', 'snap-1', 'run-1', 'USD', 'ring-110', 'genome-1.1.0', ?, ?, 0, '2026-01-02T00:00:00Z')",
                (json.dumps(vector_110), json.dumps(descriptors_110)),
            )
            self.conn.execute(
                "INSERT INTO fingerprints (dataset_id, snapshot_id, run_id, currency, ring_id, "
                "descriptor_version, vector_json, descriptors_json, budget_exhausted, as_of) "
                "VALUES ('ds-1', 'snap-1', 'run-1', 'USD', 'ring-100', '1.0.0', ?, ?, 0, '2026-01-02T00:00:00Z')",
                (json.dumps(vector_100), json.dumps(descriptors_100)),
            )

        status, body = _call_wsgi(self.app, "GET", "/api/v1/fingerprints", query="dataset_id=ds-1", headers=self.hdrs)
        self.assertEqual(status, 200)
        by_ring = {item["ring_id"]: item for item in body["items"]}

        fp110 = by_ring["ring-110"]
        self.assertEqual(len(fp110["vector"]), 55)
        self.assertEqual(len(fp110["descriptors"]), 55)
        self.assertIsNone(fp110["descriptors"][0]["value"])
        self.assertEqual(fp110["descriptors"][1]["value"], 0)
        self.assertIsNot(fp110["descriptors"][1]["value"], None)
        self.assertEqual(fp110["descriptors"][2]["value"], 2.5)
        self.assertEqual(fp110["descriptors"][2]["unit"], "ratio")
        self.assertEqual(fp110["vector"][2], 2.5)

        fp100 = by_ring["ring-100"]
        self.assertEqual(fp100["descriptor_version"], "1.0.0")
        self.assertEqual(fp100["vector"], vector_100)
        self.assertTrue(all("value" not in d for d in fp100["descriptors"]))


if __name__ == "__main__":
    unittest.main()
