"""Exercise the installed wheel, without importing the source package."""
import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import unittest

import stratum_native as native


CRATES = Path(__file__).resolve().parents[2]
JOB = CRATES / "stratum-cli/tests/job.json"
CLI = os.environ.get("STRATUM_CLI", str(CRATES / "target/debug/stratum-cli") +
                     (".exe" if os.name == "nt" else ""))


def job():
    return json.loads(JOB.read_text())


def cli(payload):
    return subprocess.run([CLI, "afce"], input=json.dumps(payload),
                          text=True, capture_output=True, timeout=60)


def execute(payload):
    handle = native.load_snapshot(payload["batch"], payload["manifest"])
    try:
        return native.run_afce(handle, payload["request"], payload["config"])
    finally:
        native.close_snapshot(handle)


class WorkerTests(unittest.TestCase):
    def test_same_handle_rejects_conflicting_retry_but_allows_trace(self):
        data = job()
        handle = native.load_snapshot(data["batch"], data["manifest"])
        self.addCleanup(native.close_snapshot, handle)
        first = native.run_afce(handle, data["request"], data["config"])
        replay = native.run_afce(handle, data["request"], dict(data["config"], trace_limit=1))
        self.assertEqual(first["manifest_sha256"], replay["manifest_sha256"])
        with self.assertRaisesRegex(native.NativeError, "^run_conflict$"):
            native.run_afce(handle, data["request"], dict(data["config"], gap_seconds=299))
        other = native.run_afce(handle, dict(data["request"], run_id="second"),
                                dict(data["config"], gap_seconds=299))
        self.assertEqual(other["manifest"]["leads"], [])

    def test_cli_matches_wheel(self):
        for budget, width, gap in [(100, None, 600), (1, None, 600),
                                   (100, 1, 600), (100, None, 299)]:
            with self.subTest(budget=budget, width=width, gap=gap):
                data = job()
                data["request"]["max_states"] = budget
                data["config"].update(width=width, gap_seconds=gap)
                result = cli(data)
                self.assertEqual(result.returncode, 0, result.stderr)
                a, b = json.loads(result.stdout), execute(data)
                for response in (a, b):
                    if width:
                        self.assertIsNone(response["v1"])
                        self.assertFalse(response["manifest"]["certified"])
                    else:
                        metrics = response["v1"]["metrics"]
                        self.assertGreaterEqual(metrics.pop("elapsed_ms"), 0)
                        self.assertEqual(response["v1"]["result"]["budget_exhausted"],
                                         budget == 1)
                self.assertEqual(a, b)

    def test_snapshot_is_pinned_and_close_is_idempotent(self):
        data = job()
        handle = native.load_snapshot(data["batch"], data["manifest"])
        data["batch"].clear()
        data["manifest"].clear()

        def run(_):
            return native.run_afce(handle, data["request"], data["config"])

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(run, range(16)))
        self.assertEqual(len({r["manifest_sha256"] for r in results}), 1)
        self.assertEqual(results[0]["manifest"]["leads"][0]["source_minor"], "9000000")
        native.close_snapshot(handle)
        native.close_snapshot(handle)
        with self.assertRaisesRegex(native.NativeError, "^snapshot_closed$"):
            run(None)

    def test_replay_and_input_changes(self):
        data = job()
        baseline = execute(data)
        data["batch"].reverse()
        data["config"]["candidate"]["account_ids"].reverse()
        data["batch"].append(data["batch"][0].copy())
        self.assertEqual(execute(data)["manifest_sha256"], baseline["manifest_sha256"])
        data["config"]["gap_seconds"] = 601
        self.assertNotEqual(execute(data)["manifest"]["context_sha256"],
                            baseline["manifest"]["context_sha256"])
        data = job()
        data["batch"][0]["amount_minor"] += 1
        self.assertNotEqual(execute(data)["manifest"]["context_sha256"],
                            baseline["manifest"]["context_sha256"])

    def test_source_sequence_controls_equal_time(self):
        data = job()
        data["batch"][1]["timestamp"] = data["batch"][0]["timestamp"]
        self.assertEqual(execute(data)["manifest"]["leads"], [])
        data["manifest"]["source_sequence"] = {"TX-01": 1, "TX-02": 2}
        self.assertEqual(len(execute(data)["manifest"]["leads"]), 1)

    def test_typed_rejections(self):
        for path, value, error in [
            (("request", "snapshot_id"), "other", "snapshot_mismatch"),
            (("request", "seed_transaction_ids"), ["unknown"], "unknown_seed"),
            (("request", "max_states"), 0, "invalid_request"),
            (("config", "candidate", "ring_id"), "other", "invalid_candidate"),
            (("config", "candidate", "account_ids"), ["X"], "invalid_candidate"),
            (("config", "candidate", "score"), 1.1, "invalid_candidate"),
            (("config", "observed_at"), "2026-01-01T10:00:00Z", "invalid_config"),
            (("config", "horizon_seconds"), -1, "invalid_config"),
            (("batch", 0, "amount_minor"), -1, "invalid_batch"),
            (("manifest", "dataset_id"), "wrong", "invalid_ledger"),
        ]:
            data = job()
            obj = data
            for part in path[:-1]:
                obj = obj[part]
            obj[path[-1]] = value
            with self.subTest(path=path):
                with self.assertRaisesRegex(native.NativeError, f"^{error}$"):
                    execute(data)
        result = cli(data)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertEqual(json.loads(result.stderr), {"error": "invalid_ledger"})

    def test_invalid_number_and_path_limit(self):
        data = job()
        data["config"]["candidate"]["score"] = float("nan")
        with self.assertRaisesRegex(native.NativeError, "^invalid_json$"):
            execute(data)
        data = job()
        data["config"]["max_paths"] = 1
        data["batch"].append(dict(data["batch"][1], transaction_id="TX-03"))
        data["manifest"]["graph"]["transaction_ids"].append("TX-03")
        with self.assertRaisesRegex(native.NativeError, "^path_limit$"):
            execute(data)
