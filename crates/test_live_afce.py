"""Native acceptance check against the repository worker and intelligence adapters."""
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace
import unittest
from uuid import uuid4

import stratum_native as native
from demo import ROOT, read, schema, stable
from stratum_api.database import apply_migrations, connect
from stratum_api.database.repositories.read_queries import ReadQueryRepository
from stratum_ml.discovery.leiden import CandidateRing, CandidateRingBatch, LeidenConfig
from stratum_ml.discovery.seeds import suggest_seed_transactions
from stratum_ml.features import build_account_features
from stratum_ml.graphs.account_graph import build_account_graph
from stratum_ml.graphs.snapshot import build_transaction_snapshot
from stratum_worker.pipeline import (
    AFCEExecutionError, LoadedSnapshot, StratumIntelligenceAdapter,
    SubprocessAFCEAdapter,
)
from stratum_worker.pipeline.ml_adapter import candidates_to_afce_inputs
from stratum_worker.pipeline.afce_input import prepare_afce_envelope_payload
from stratum_worker.pipeline.intelligence_adapter import build_spectra_payload
from stratum_worker.pipeline.persistence_adapter import SQLiteLineagePersistenceAdapter


CLI = Path(os.getenv("STRATUM_CLI", ROOT / "target/release" /
                     ("stratum-cli.exe" if os.name == "nt" else "stratum-cli")))
POLICY = read(ROOT / "daily-window.json")


def generate(seed, days=1, extra_exit=False):
    plan = read(ROOT / "stratum-simulator/tests/schedule.json")
    plan["configuration"]["seed"] = seed
    cutoff = "2026-01-05T00:00:00Z"
    exit_row, receipt = plan["transfers"]
    receipt["timestamp"] = f"2026-01-{5-days:02}T00:00:00Z"
    exit_row["timestamp"] = cutoff
    if extra_exit:
        plan["transfers"].append(dict(exit_row, sequence=3, min_minor=100, max_minor=100))
        plan["configuration"]["event_count"] += 1
    # Discard simulator ordering and scenario metadata for day-resolution data.
    batch = native.generate_simulation(plan)["batch"]
    dataset = plan["scenario"]["dataset_id"]
    key = uuid4().hex
    view = build_transaction_snapshot(batch, dataset_id=dataset, snapshot_id="snap-"+key,
                                      as_of=cutoff)
    graph = build_account_graph(view, build_account_features(view, currency="INR"))
    # Declared synthetic ML input. Use the actual selector on the new graph.
    ring = CandidateRing("ring-"+key, graph.snapshot_id, ("B", "C"), 0.5)
    rings = CandidateRingBatch(dataset, graph.snapshot_id, cutoff, graph.currency,
                               graph.feature_version, "fixture", LeidenConfig(), 2, (ring,))
    hints, = suggest_seed_transactions(graph, rings, max_forward_gap_seconds=POLICY["gap_seconds"])
    handoff = SimpleNamespace(candidates=(SimpleNamespace(ring=ring, hints=hints),))
    (request, config), = candidates_to_afce_inputs(
        handoff, run_id="run-"+key, observed_at=cutoff, **POLICY)
    common = dict(schema_version="1.0.0", graph_id="graph-"+key, as_of=cutoff)
    manifest = dict(dataset_id=dataset,
                    snapshot=dict(common, snapshot_id=graph.snapshot_id),
                    graph=dict(common, account_ids=list(graph.account_ids),
                               transaction_ids=[r["transaction_id"] for r in batch]))
    snapshot = LoadedSnapshot(dataset, "synthetic-v1", graph.snapshot_id, cutoff,
                              graph.currency, dict(batch=batch, manifest=manifest))
    envelope = prepare_afce_envelope_payload(snapshot=snapshot,
                                             job_configuration={"afce_config": config})
    return request, replace(snapshot, payload=envelope)


class LiveAFCE(unittest.TestCase):
    worker = SubprocessAFCEAdapter(CLI)

    def binding(self, request, snapshot):
        data = snapshot.payload
        handle = native.load_snapshot(data["batch"], data["manifest"])
        try:
            return native.run_afce(handle, request, data["config"])
        finally:
            native.close_snapshot(handle)

    def run_checked(self, request, snapshot):
        data = snapshot.payload
        config = data["config"]
        schema("engine/afce-request", request)
        schema("ml/candidate-ring", config["candidate"])
        for key in ("graph", "snapshot"):
            schema("domain/"+key, data["manifest"][key])
        events = {row["transaction_id"]: row for row in data["batch"]}
        for row in events.values():
            schema("domain/transaction", row)
        output = self.worker.run(request, snapshot=snapshot)
        response = self.binding(request, snapshot)
        # Inspect the complete CLI manifest too. AFCEOutput projects only v1 records.
        proc = subprocess.run([CLI, "afce"], input=json.dumps(dict(data, request=request)),
                              capture_output=True, text=True, timeout=30, check=True)
        self.assertEqual(stable(json.loads(proc.stdout)), stable(response))
        wire = response["v1"]
        self.assertEqual(output.result, wire["result"])
        self.assertEqual(list(output.allocations), wire["allocations"])
        self.assertEqual(list(output.afce_evidence), wire["evidence"])
        self.assertEqual(output.lineage_ring_ids, {snapshot.snapshot_id: request["ring_id"]})
        schema("engine/afce-result", output.result)
        schema("engine/search-metrics", output.metrics)
        self.assertEqual(output.result["run_id"], request["run_id"])
        self.assertEqual(output.metrics["run_id"], request["run_id"])
        for field in ("explored", "pruned"):
            self.assertEqual(output.metrics[field], wire["metrics"][field])
        self.assertLessEqual(output.metrics["explored"], request["max_states"])
        self.assertEqual(output.result["snapshot_id"], snapshot.snapshot_id)
        self.assertEqual(output.result["allocation_ids"], [a["allocation_id"] for a in output.allocations])
        self.assertEqual(output.result["evidence_ids"], [e["evidence_id"] for e in output.afce_evidence])
        winners = [lead for lead in response["manifest"]["leads"] if lead["support"]["rank"] == 1]
        self.assertEqual([lead["evidence"] for lead in winners], wire["evidence"])
        self.assertEqual([a for lead in winners for a in lead["allocations"]], wire["allocations"])
        for row in output.allocations:
            schema("engine/flow-allocation", row)
            event = events[row["transaction_id"]]
            self.assertEqual(row["run_id"], request["run_id"])
            self.assertEqual(row["currency"], event["currency"])
            self.assertLessEqual(row["amount_minor"], event["amount_minor"])
        for evidence in output.afce_evidence:
            schema("investigation/evidence", evidence)
            self.assertEqual(evidence["run_id"], request["run_id"])
            self.assertEqual(set(evidence["transaction_ids"]),
                             {a["transaction_id"] for a in output.allocations})
            self.assertTrue(set(evidence["transaction_ids"]) <= events.keys())
            self.assertEqual(evidence["observed_at"], snapshot.as_of)
        return output, response["manifest"]

    def test_two_new_snapshots_with_replay_and_intelligence(self):
        seen = set()
        conn = connect(":memory:")
        self.addCleanup(conn.close)
        apply_migrations(conn)
        writer = SQLiteLineagePersistenceAdapter(conn)
        reader = ReadQueryRepository(conn)
        runs = []
        for seed in (41, 42):
            request, snapshot = generate(seed)
            output, manifest = self.run_checked(request, snapshot)
            first, last = snapshot.payload["batch"]
            ids = [first["transaction_id"], last["transaction_id"]]
            self.assertEqual(request["seed_transaction_ids"], ids[:1])
            self.assertEqual(first["destination_account_id"], last["source_account_id"])
            self.assertLess(first["timestamp"], last["timestamp"])
            lead, = manifest["leads"]
            self.assertEqual(lead["paths"], [[ids, 800]])
            self.assertEqual(lead["evidence"], output.afce_evidence[0])
            self.assertEqual([a["amount_minor"] for a in output.allocations], [800, 800])
            self.assertEqual(manifest["partitions"][0]["outcome"], "witness")
            keys = {snapshot.snapshot_id, output.run_id, request["ring_id"], *ids,
                    *output.result["allocation_ids"], *output.result["evidence_ids"]}
            self.assertTrue(seen.isdisjoint(keys))
            seen.update(keys)
            payload = build_spectra_payload(snapshot=snapshot, afce_request=request,
                                            afce_config=snapshot.payload["config"], afce_output=output)
            intelligence = StratumIntelligenceAdapter().process(
                output, snapshot=replace(snapshot, payload=payload))
            self.assertTrue(intelligence.roles)
            self.assertTrue(intelligence.bystander_assessments)
            for role in intelligence.roles:
                schema("intelligence/account-role", role)
            for assessment in intelligence.bystander_assessments:
                schema("intelligence/bystander-assessment", assessment)
                self.assertTrue(set(assessment["evidence_ids"]) <= set(output.result["evidence_ids"]))
            writer.persist_run(snapshot=snapshot, run_id=output.run_id, ml_output=None,
                               afce_output=output, intelligence_output=intelligence)
            runs.append((snapshot, output))
            if seed == 41:
                original = request, snapshot, output.result
        request, snapshot, saved = original
        self.assertEqual(self.worker.run(request, snapshot=snapshot).result, saved)
        # Read both after the second write to catch cross-run replacement.
        for snapshot, output in runs:
            stored = reader.get_afce_analysis(output.run_id)
            self.assertEqual(stored["snapshot_id"], snapshot.snapshot_id)
            self.assertEqual(stored["metrics"], output.metrics)
            for field in ("allocation_ids", "evidence_ids", "budget_exhausted"):
                self.assertEqual(stored["result"][field], output.result[field])
            self.assertEqual(stored["result"]["lineage_ring_ids"], output.lineage_ring_ids)
            record, = reader.get_evidence_by_ids(
                evidence_ids=stored["result"]["evidence_ids"], dataset_id=snapshot.dataset_id)
            self.assertEqual(record["snapshot_id"], snapshot.snapshot_id)
            for key, value in output.afce_evidence[0].items():
                self.assertEqual(record[key], value)

    def test_worker_preserves_unicode_run_id(self):
        request, snapshot = generate(43)
        request["run_id"] += "-₹-🧭"
        self.run_checked(request, snapshot)

    def test_daily_boundaries_and_partial_status(self):
        self.assertEqual(POLICY, dict(depth=2, gap_seconds=172800, horizon_seconds=172800))
        for days in (0, 1, 2, 3):
            request, snapshot = generate(77, days)
            snapshot.payload["batch"].reverse()
            result, manifest = self.run_checked(request, snapshot)
            part, = manifest["partitions"]
            self.assertEqual(part["outcome"], {1: "witness", 2: "zero_reward_witness"}
                             .get(days, "no_eligible_paths"))
            self.assertEqual(int(part["best"]), 800 * 5000 if days == 1 else 0)
            if days in (0, 3):
                self.assertFalse(result.allocations or result.afce_evidence or manifest["leads"])
        request, snapshot = generate(78)
        result, manifest = self.run_checked(dict(request, max_states=1), snapshot)
        self.assertTrue(result.result["budget_exhausted"])
        self.assertFalse(manifest["certified"])

    def test_path_limit_is_a_failure_and_retry_is_clean(self):
        request, snapshot = generate(79, extra_exit=True)
        config = snapshot.payload["config"]
        config["max_paths"] = 1
        with self.assertRaisesRegex(AFCEExecutionError, "path_limit"):
            self.worker.run(request, snapshot=snapshot)
        with self.assertRaisesRegex(native.NativeError, "^path_limit$"):
            self.binding(request, snapshot)
        failed = subprocess.run([CLI, "afce"], input=json.dumps(dict(snapshot.payload, request=request)),
                                capture_output=True, text=True, timeout=30)
        self.assertNotEqual(failed.returncode, 0)
        self.assertEqual(failed.stdout, "")
        self.assertEqual(json.loads(failed.stderr), {"error": "path_limit"})
        config["max_paths"] = 2
        result, manifest = self.run_checked(dict(request, run_id="retry-"+request["run_id"]), snapshot)
        self.assertEqual(len(result.afce_evidence), 1)
        lead, = (item for item in manifest["leads"] if item["support"]["rank"] == 1)
        source, = request["seed_transaction_ids"]
        exits = {row["transaction_id"]: row["amount_minor"] for row in snapshot.payload["batch"]
                 if row["transaction_id"] != source}
        self.assertCountEqual(lead["paths"], [[[source, end], amount] for end, amount in exits.items()])
        self.assertCountEqual(lead["support"]["transitions"],
                              [{"from": source, "to": end, "amount_minor": amount}
                               for end, amount in exits.items()])
        self.assertCountEqual([(a["transaction_id"], a["amount_minor"]) for a in result.allocations],
                              [(source, sum(exits.values())), *exits.items()])

    def test_candidate_lineage_is_checked(self):
        request, snapshot = generate(80)
        ring = snapshot.payload["config"]["candidate"]
        ring.update(dataset_id=snapshot.dataset_id, run_id=request["run_id"], currency=snapshot.currency)
        self.run_checked(request, snapshot)
        for key, bad in [("dataset_id", "other"), ("run_id", "stale"), ("currency", "USD")]:
            original = ring[key]
            ring[key] = bad
            with self.assertRaisesRegex(AFCEExecutionError, "invalid_candidate"):
                self.worker.run(request, snapshot=snapshot)
            ring[key] = original
