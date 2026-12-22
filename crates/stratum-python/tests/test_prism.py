import copy
import json
import subprocess
import unittest

import stratum_native as native
from test_worker import CLI, job


def request(*ids):
    return dict(schema_version="1.0.0", run_id="R1", scenario_id="P1",
                excluded_account_ids=list(ids))


class PrismTests(unittest.TestCase):
    def setUp(self):
        self.data = job()
        self.data["manifest"]["graph"]["account_ids"].append("X")
        self.handle = native.load_snapshot(self.data["batch"], self.data["manifest"])
        self.addCleanup(native.close_snapshot, self.handle)
        self.base = self.afce()

    def afce(self):
        return native.run_afce(self.handle, self.data["request"], self.data["config"])

    def test_middle_exclusion_masks_both_edges_and_preserves_source(self):
        original = copy.deepcopy(self.base)
        result = native.run_prism(self.handle, self.base, request("B"))
        self.assertEqual(result["excluded_event_count"], 2)
        self.assertEqual(result["result"]["affected_account_ids"], ["A", "B", "C"])
        self.assertEqual(result["comparisons"][0]["status"], "no_eligible_seeds")
        self.assertEqual(result["comparisons"][0]["source_delta_minor"], "9000000")
        self.assertEqual(result["simulated"]["v1"]["allocations"], [])
        self.assertEqual(result["simulated"]["v1"]["metrics"]["explored"], 0)
        self.assertEqual(self.base, original)
        replay = self.afce()
        self.assertEqual(replay["manifest_sha256"], original["manifest_sha256"])
        self.assertEqual(replay["v1"]["allocations"], original["v1"]["allocations"])
        end = native.run_prism(self.handle, self.base, request("C"))
        self.assertEqual(end["comparisons"][0]["status"], "no_witness")
        self.assertEqual(end["comparisons"][0]["eligible_seed_ids"], ["TX-01"])

    def test_unreachable_exclusion_and_cli_parity(self):
        scenario = request("X")
        result = native.run_prism(self.handle, self.base, scenario)
        self.assertEqual(result["comparisons"][0]["objective_delta_numerator"], "0")
        self.assertEqual(result["result"]["affected_account_ids"], ["X"])
        simulated = result["simulated"]["v1"]
        self.assertNotEqual(simulated["result"]["run_id"], "R1")
        self.assertEqual(simulated["result"]["run_id"], result["result"]["simulated_run_id"])
        for key in ["allocation_ids", "evidence_ids"]:
            self.assertTrue(set(simulated["result"][key]).isdisjoint(self.base["v1"]["result"][key]))
        payload = dict(batch=self.data["batch"], manifest=self.data["manifest"],
                       baseline=self.base, request=scenario)
        process = subprocess.run([CLI, "prism"], input=json.dumps(payload),
                                 text=True, capture_output=True, timeout=60)
        self.assertEqual(process.returncode, 0, process.stderr)
        other = json.loads(process.stdout)
        for value in (result, other):
            value["simulated"]["v1"]["metrics"].pop("elapsed_ms")
        self.assertEqual(result, other)

    def test_stale_or_tampered_baseline(self):
        for field in ("manifest_sha256", "manifest", "v1"):
            changed = copy.deepcopy(self.base)
            if field == "manifest_sha256":
                changed[field] = "wrong"
            elif field == "manifest":
                changed[field]["context"]["max_states"] = 1
            else:
                changed[field]["allocations"][0]["amount_minor"] = 1
            with self.assertRaisesRegex(native.NativeError, "stale_baseline"):
                native.run_prism(self.handle, changed, request("B"))
        self.data["batch"][0]["amount_minor"] += 1
        other = native.load_snapshot(self.data["batch"], self.data["manifest"])
        self.addCleanup(native.close_snapshot, other)
        with self.assertRaisesRegex(native.NativeError, "stale_baseline"):
            native.run_prism(other, self.base, request("A"))

    def test_scenario_validation_and_order(self):
        for scenario, code in [(request(), "invalid_scenario"),
                               (request("B", "B"), "invalid_scenario"),
                               (request("unknown"), "unknown_account"),
                               (dict(request("A"), run_id="R2"), "stale_baseline"),
                               (dict(request("A"), extra=1), "invalid_scenario")]:
            with self.assertRaisesRegex(native.NativeError, code):
                native.run_prism(self.handle, self.base, scenario)
        a = native.run_prism(self.handle, self.base, request("X", "B"))
        b = native.run_prism(self.handle, self.base, request("B", "X"))
        self.assertEqual(a["simulated"]["manifest_sha256"], b["simulated"]["manifest_sha256"])
        with self.assertRaisesRegex(native.NativeError, "stale_baseline"):
            native.run_prism(self.handle, a["simulated"], request("A"))

    def test_partial_and_heuristic_comparisons(self):
        for width in (None, 1):
            run_id = f"partial-{width}"
            self.data["request"]["run_id"] = run_id
            self.data["request"]["max_states"] = 1
            self.data["config"]["width"] = width
            partial = self.afce()
            result = native.run_prism(self.handle, partial, dict(request("X"), run_id=run_id))
            self.assertFalse(result["baseline_certified"])
            self.assertFalse(result["comparisons"][0]["certified_comparison"])
            self.assertEqual(result["baseline_stop"], "state_limit")
            self.assertEqual(result["simulated"]["manifest"]["stop"], "state_limit")
            if width:
                self.assertIsNone(result["simulated"]["v1"])
