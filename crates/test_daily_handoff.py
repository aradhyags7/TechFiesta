"""Exercise the worker's actual AFCE defaults with day-precision synthetic transfers."""
import json
import os
import subprocess
from tempfile import TemporaryDirectory
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
import unittest

from stratum_worker.pipeline import LoadedSnapshot, SubprocessAFCEAdapter, candidate_to_afce_inputs
from stratum_worker.pipeline.afce_input import prepare_afce_envelope_payload
from stratum_worker.pipeline.adapters import IntelligenceOutput
from stratum_worker.pipeline.persistence_adapter import SQLiteLineagePersistenceAdapter
from scripts.build_amlsim_demo_db import apply_migrations, connect, materialize_live_case_records
from crates.check_daily_pair import check


ROOT = Path(__file__).resolve().parent
CLI = ROOT / "target/release" / ("stratum-cli.exe" if os.name == "nt" else "stratum-cli")


def run_case(*, days=1, states=1000, override=None):
    job = json.loads((ROOT / "stratum-cli/tests/job.json").read_text())
    cutoff = "2017-02-11T00:00:00Z"
    job["batch"][0]["timestamp"] = f"2017-02-{11-days:02}T00:00:00Z"
    job["batch"][1]["timestamp"] = cutoff
    manifest = job["manifest"]
    for key in ("graph", "snapshot"):
        manifest[key]["as_of"] = cutoff
    ring = SimpleNamespace(**job["config"]["candidate"])
    candidate = SimpleNamespace(ring=ring, hints=SimpleNamespace(seed_transaction_ids=["TX-01"]))
    request, config = candidate_to_afce_inputs(
        SimpleNamespace(candidates=[candidate]), run_id="daily", observed_at=cutoff,
        max_states=states)
    meta = dict(dataset_id=manifest["dataset_id"], dataset_version="fixture",
                snapshot_id=ring.snapshot_id, as_of=cutoff, currency="INR")
    envelope = prepare_afce_envelope_payload(
        snapshot=LoadedSnapshot(**meta, payload=job),
        job_configuration={"afce_config": {**config, **(override or {})}})
    return SubprocessAFCEAdapter(cli_path=os.environ.get("STRATUM_CLI", CLI)).run(
        request, snapshot=LoadedSnapshot(**meta, payload=envelope))


class DailyHandoff(unittest.TestCase):
    def test_pair_check_uses_source_rows_and_counts_alternatives(self):
        result = run_case(override=json.loads((ROOT / "daily-window.json").read_text()))
        snapshot = LoadedSnapshot(result.dataset_id, "fixture", result.snapshot_id,
                                  "2017-02-11T00:00:00Z", result.currency)
        prefix = result.result["evidence_ids"][0][:8]
        first, last = json.loads((ROOT / "stratum-cli/tests/job.json").read_text())["batch"]
        first["timestamp"] = "2017-02-10T00:00:00Z"
        last["timestamp"] = snapshot.as_of
        with TemporaryDirectory() as tmp, closing(connect(":memory:")) as db:
            apply_migrations(db)
            SQLiteLineagePersistenceAdapter(db).persist_run(
                snapshot=snapshot, run_id=result.run_id, afce_output=result,
                ml_output=None, intelligence_output=IntelligenceOutput())
            ledger = Path(tmp) / "transactions.jsonl"
            def verify():
                rows = [last, first, dict(last, transaction_id="alternative"),
                        dict(last, transaction_id="future", timestamp="2017-02-12T00:00:00Z")]
                ledger.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
                return check(db, ledger, snapshot.snapshot_id, prefix)
            pair = verify()
            self.assertEqual(pair["ordered_ids"], ["TX-01", "TX-02"])
            self.assertEqual((pair["next_day_exits"], pair["second_day_exits"]), (2, 0))
            last["source_account_id"] = "X"
            with self.assertRaisesRegex(ValueError, "disconnected"):
                verify()

    def test_daily_engine_boundaries(self):
        policy = json.loads((ROOT / "daily-window.json").read_text())
        self.assertEqual(policy, dict(depth=2, gap_seconds=172800, horizon_seconds=172800))
        for days, sequence, reward in [
            (0, {}, None), (0, {"TX-01": 1}, None),
            (0, {"TX-01": 1, "TX-02": 1}, None),
            (0, {"TX-01": 2, "TX-02": 1}, None),
            (0, {"TX-01": 1, "TX-02": 2}, 10000),
            (1, {}, 5000), (2, {}, 0), (3, {}, None)
        ]:
            with self.subTest(days=days, sequence=sequence):
                job = json.loads((ROOT / "stratum-cli/tests/job.json").read_text())
                job["config"].update(policy)
                job["manifest"]["source_sequence"] = sequence
                for row, day in zip(job["batch"], [11-days, 11]):
                    row["timestamp"] = f"2017-02-{day:02}T00:00:00Z"
                job["batch"].reverse()
                proc = subprocess.run([os.environ.get("STRATUM_CLI", CLI), "afce"],
                                      input=json.dumps(job), text=True, capture_output=True,
                                      timeout=30, check=True)
                response = json.loads(proc.stdout)
                part, = response["manifest"]["partitions"]
                self.assertEqual(part["eligible_paths"], int(reward is not None))
                self.assertEqual(len(response["v1"]["evidence"]), int(reward is not None))
                if reward is not None:
                    lead, = response["manifest"]["leads"]
                    self.assertEqual(lead["paths"], [[["TX-01", "TX-02"], 9000000]])
                    self.assertEqual(int(part["best"]), reward * 9000000)

    def test_case_preserves_input_ring_independently_of_evidence(self):
        policy = json.loads((ROOT / "daily-window.json").read_text())
        for override, expected in [(None, 0), (policy, 1)]:
            result = run_case(override=override)
            snapshot = LoadedSnapshot(result.dataset_id, "fixture", result.snapshot_id,
                                      "2017-02-11T00:00:00Z", result.currency)
            with closing(connect(":memory:")) as db:
                apply_migrations(db)
                SQLiteLineagePersistenceAdapter(db).persist_run(
                    snapshot=snapshot, run_id=result.run_id, afce_output=result,
                    ml_output=None, intelligence_output=IntelligenceOutput())
                materialize_live_case_records(
                    db, dataset_id=result.dataset_id, snapshot_id=result.snapshot_id,
                    run_id=result.run_id, currency=result.currency, as_of=snapshot.as_of,
                    case_id="fixture-case", ring_ids=list(result.lineage_ring_ids.values()),
                    evidence_ids=result.result["evidence_ids"], risk_scores=[], model_version="fixture")
                rings, evidence = db.execute("SELECT ring_ids_json, evidence_ids_json FROM cases").fetchone()
                self.assertEqual(json.loads(rings), ["C1"])
                self.assertEqual(json.loads(evidence), result.result["evidence_ids"])
                self.assertEqual(len(json.loads(evidence)), expected)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM evidence_records").fetchone()[0],
                                 expected)

    def test_default_limits_leave_no_witness_even_with_more_states(self):
        for budget in (1000, 10000):
            result = run_case(states=budget)
            self.assertEqual(result.metrics["explored"], 1)
            self.assertFalse(result.result["budget_exhausted"])
            self.assertEqual(result.result["evidence_ids"], [])
            self.assertEqual(result.lineage_ring_ids, {"S1": "C1"})

    def test_daily_window_does_not_invent_same_day_order(self):
        policy = json.loads((ROOT / "daily-window.json").read_text())
        tied = run_case(days=0, override=policy)
        self.assertEqual(tied.result["evidence_ids"], [])
        next_day = run_case(override=policy)
        self.assertEqual(len(next_day.result["evidence_ids"]), 1)
        self.assertEqual(len(next_day.result["allocation_ids"]), 2)
        self.assertEqual(next_day.lineage_ring_ids, {"S1": "C1"})
