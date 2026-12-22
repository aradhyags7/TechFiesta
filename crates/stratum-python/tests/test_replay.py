import json
import subprocess
import unittest

import stratum_native as native
from test_worker import CLI, CRATES, job, execute, cli


def schedule():
    return json.loads((CRATES / "stratum-simulator/tests/schedule.json").read_text())


def historical():
    data = job()
    data["manifest"]["history"] = {
        "visibility": "observed", "model_version": "fixture-v1",
        "model_cutoff": "2025-12-01T00:00:00Z",
        "candidate_as_of": "2026-01-01T10:05:00Z",
        "arrivals": [dict(transaction_id=e["transaction_id"], available_at=e["timestamp"])
                     for e in data["batch"]]}
    return data


class ReplayTests(unittest.TestCase):
    def test_seeded_schedule_into_afce_and_prism(self):
        plan = schedule()
        output = native.generate_simulation(plan)
        proc = subprocess.run([CLI, "simulate"], input=json.dumps(plan), text=True,
                              capture_output=True, timeout=60, check=True)
        self.assertEqual(json.loads(proc.stdout), output)
        data = historical()
        data["batch"] = output["batch"]
        manifest = data["manifest"]
        manifest["source_sequence"] = output["source_sequence"]
        ids = [e["transaction_id"] for e in data["batch"]]
        manifest["graph"]["transaction_ids"] = ids
        for row, key in zip(manifest["history"]["arrivals"], ids):
            row["transaction_id"] = key
        data["request"]["seed_transaction_ids"] = ids[:1]
        data["config"]["trace_limit"] = 10
        handle = native.load_snapshot(data["batch"], manifest)
        self.addCleanup(native.close_snapshot, handle)
        baseline = native.run_afce(handle, data["request"], data["config"])
        self.assertEqual(baseline["manifest"]["leads"][0]["source_minor"], "800")
        self.assertEqual(baseline["trace"]["events"][0]["transaction_ids"], ids)
        scenario = dict(schema_version="1.0.0", scenario_id="P1", run_id="R1",
                        excluded_account_ids=["B"])
        result = native.run_prism(handle, baseline, scenario)
        self.assertEqual(result["comparisons"][0]["source_delta_minor"], "800")
        self.assertNotIn("SYN-1", json.dumps(baseline))
        self.assertEqual(result["baseline_manifest_sha256"], baseline["manifest_sha256"])

    def test_simulation_boundaries(self):
        plan = schedule()
        plan["opening_balances"][0]["amount_minor"] = 0
        with self.assertRaisesRegex(native.NativeError, "insufficient_funds"):
            native.generate_simulation(plan)
        plan = schedule()
        plan["ground_truth"] = {}
        with self.assertRaisesRegex(native.NativeError, "invalid_schedule"):
            native.generate_simulation(plan)

    def test_late_and_future_rows_cannot_change_history(self):
        data = historical()
        original = execute(data)
        history = data["manifest"]["history"]
        for key, timestamp in [("late", "2026-01-01T10:01:00Z"),
                               ("future", "2026-01-02T10:00:00Z")]:
            data["batch"].append(dict(data["batch"][1], transaction_id=key, timestamp=timestamp))
            history["arrivals"].append(dict(transaction_id=key, available_at="2026-01-02T11:00:00Z"))
        data["manifest"]["source_sequence"] = {"late": 2, "future": 3}
        replay = execute(data)
        self.assertEqual(replay["manifest_sha256"], original["manifest_sha256"])
        self.assertEqual(replay["v1"]["result"], original["v1"]["result"])
        history["arrivals"][2]["available_at"] = "2026-01-01T10:02:00Z"
        with self.assertRaisesRegex(native.NativeError, "invalid_ledger"):
            execute(data)

    def test_missing_visibility_and_future_scores_fail_closed(self):
        for key in ("candidate_as_of", "model_cutoff"):
            data = historical()
            data["manifest"]["history"][key] = "2026-02-01T00:00:00Z"
            with self.assertRaisesRegex(native.NativeError, "invalid_history"):
                execute(data)
        data = historical()
        history = data["manifest"]["history"]
        history.pop("arrivals")
        with self.assertRaisesRegex(native.NativeError, "invalid_history"):
            execute(data)
        history["visibility"] = "retrospective"
        context = execute(data)["manifest"]["context"]
        self.assertEqual(context["history"]["visibility"], "retrospective")

    def test_trace_is_a_bounded_prefix_and_does_not_change_result(self):
        data = historical()
        base = execute(data)
        self.assertNotIn("trace", base)
        data["config"]["trace_limit"] = 10
        full = execute(data)
        trace = full["trace"]
        self.assertEqual(trace, json.loads(cli(data).stdout)["trace"])
        self.assertEqual(trace["explored"], len(trace["events"]))
        self.assertEqual(trace["safe_pruned"], full["v1"]["metrics"]["pruned"])
        first = trace["events"][0]
        self.assertEqual(first["incumbent"]["hypothesis_id"],
                         full["manifest"]["leads"][0]["hypothesis_id"])
        self.assertEqual(trace["events"][1]["parent"], first["state"])
        data["config"]["trace_limit"] = 1
        short = execute(data)
        self.assertEqual(short["trace"]["events"], [first])
        self.assertEqual(short["trace"]["dropped_events"], trace["explored"] - 1)
        for result in (full, short):
            self.assertEqual(result["manifest_sha256"], base["manifest_sha256"])
            self.assertEqual(result["v1"]["result"], base["v1"]["result"])

    def test_trace_records_heuristic_loss_and_stop(self):
        data = job()
        data["request"]["max_states"] = 1
        data["config"].update(width=1, trace_limit=2)
        trace = execute(data)["trace"]
        self.assertEqual(trace["stop"], "state_limit")
        self.assertEqual(trace["heuristic_dropped"], 1)
        self.assertIn(trace["events"][0]["heuristic_drop"], trace["events"][0]["children"])
        self.assertFalse(trace["certified"])
