import unittest
from copy import deepcopy

from stratum_ml.explainability.alert import render_alert


class AlertTest(unittest.TestCase):
    def setUp(self):
        self.candidate = {"ring_id": "r", "snapshot_id": "s", "account_ids": ["A", "B", "C"], "score": 0.9}
        record = {"evidence_id": "e1", "run_id": "run", "transaction_ids": ["tx1", "tx2"]}
        allocations = [
            {"allocation_id": f"a{i}", "run_id": "run", "transaction_id": f"tx{i}", "amount_minor": 900,
             "currency": "INR"} for i in (1, 2)
        ]
        self.response = {
            "manifest": {
                "certified": True,
                "context": {"ring_id": "r", "snapshot_id": "s", "run_id": "run", "candidate_score": 0.9,
                            "candidate_accounts": ["A", "B", "C"]},
                "leads": [{"evidence": deepcopy(record), "allocations": deepcopy(allocations), "source_minor": "900",
                           "support": {"currency": "INR"}, "paths": [[['tx1', 'tx2'], 900]]}],
            },
            "v1": {"result": {"run_id": "run", "snapshot_id": "s", "budget_exhausted": False,
                              "evidence_ids": ["e1"], "allocation_ids": ["a1", "a2"]},
                   "evidence": [record], "allocations": allocations},
        }

    def test_alert_counts_amount_once_and_cites_selected_evidence(self):
        record = render_alert("case", self.candidate, self.response)
        self.assertEqual(record["evidence_ids"], ["e1"])
        self.assertIn("900 INR minor units at source", record["text"])
        self.assertIn("tx1 → tx2", record["text"])

    def test_uncertified_run_keeps_attribution_out_of_the_alert(self):
        self.response["manifest"]["certified"] = False
        record = render_alert("case", self.candidate, self.response)
        self.assertEqual(record["evidence_ids"], [])
        self.assertIn("Certified AFCE evidence is unavailable", record["text"])
        self.assertNotIn("900 INR", record["text"])

    def test_rejects_mismatched_context_and_unreconciled_amount(self):
        with self.assertRaisesRegex(ValueError, "does not match the candidate"):
            render_alert("case", dict(self.candidate, snapshot_id="other"), self.response)
        self.response["manifest"]["leads"][0]["source_minor"] = "1800"
        with self.assertRaisesRegex(ValueError, "do not reconcile"):
            render_alert("case", self.candidate, self.response)

    def test_rejects_unresolved_evidence(self):
        self.response["v1"]["result"]["evidence_ids"] = ["missing"]
        with self.assertRaisesRegex(ValueError, "evidence references do not resolve"):
            render_alert("case", self.candidate, self.response)

    def test_multiple_witnesses_require_a_selection(self):
        v1 = self.response["v1"]
        v1["evidence"].append(dict(v1["evidence"][0], evidence_id="e2"))
        v1["result"]["evidence_ids"].append("e2")
        with self.assertRaisesRegex(ValueError, "Select one evidence ID"):
            render_alert("case", self.candidate, self.response)
        record = render_alert("case", self.candidate, self.response, evidence_id="e1")
        self.assertEqual(record["evidence_ids"], ["e1"])

    def test_rejects_stale_roles_and_foreign_assessment_evidence(self):
        role = {"ring_id": "r", "snapshot_id": "old", "account_id": "B", "role": "pass_through"}
        with self.assertRaisesRegex(ValueError, "Spectra role"):
            render_alert("case", self.candidate, self.response, roles=[role])
        row = {"account_id": "B", "run_id": "run", "currency": "INR", "review_required": True,
               "evidence_ids": ["other"], "exposure_minor": 0}
        with self.assertRaisesRegex(ValueError, "Aegis assessment"):
            render_alert("case", self.candidate, self.response, assessments=[row])
