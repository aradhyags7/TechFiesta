"""Evaluate planted groups over the small IBM AMLSim sample."""

import argparse
import csv
import json
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest import TestCase

from run_afce_fixture import evaluate_l9, invoke, validate
from stratum_ml.discovery.leiden import CandidateRing
from stratum_ml.discovery.seeds import RingSeedHints
from stratum_ml.features import build_account_features
from stratum_ml.graphs.account_graph import build_account_graph
from stratum_ml.graphs.snapshot import build_transaction_snapshot
from stratum_ml.inference.handoff import prepare_worker_handoff
from stratum_ml.training.graphsage import GraphSAGEConfig, train_graphsage
from stratum_ml.training.split import AccountLabel, SplitBoundaries, build_chronological_split


DATASET = "amlsim-planted-v1"
TRUTH = Path(__file__).with_name("fixtures") / "amlsim_planted_truth.json"
GAP_SECONDS = 600


def utc(value):
    return value.isoformat().replace("+00:00", "Z")


def transfer(tx_id, source, destination, amount, timestamp):
    return {
        "schema_version": "1.0.0", "dataset_id": DATASET, "transaction_id": tx_id,
        "source_account_id": source, "destination_account_id": destination,
        "amount_minor": amount, "currency": "USD", "timestamp": utc(timestamp),
    }


def background(path):
    base = datetime(2017, 1, 1, tzinfo=timezone.utc)
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            amount = Decimal(row["TXN_AMOUNT_ORIG"]) * 100
            if amount != amount.to_integral_value() or row["tx_count"] != "1" or row["start"] != row["end"]:
                raise ValueError("Expected the single-transfer IBM sample rows with cent precision")
            yield transfer(
                "ibm-" + row["TXN_ID"], "ibm-" + row["ACCOUNT_ID"],
                "ibm-" + row["COUNTER_PARTY_ACCOUNT_NUM"], int(amount), base + timedelta(days=int(row["start"])),
            )


def plant(prefix, day):
    start = datetime.fromisoformat(day + "T12:00:00+00:00")
    def event(tag, source, destination, amount, offset):
        return transfer(f"{prefix}-{tag}", f"{prefix}-{source}", f"{prefix}-{destination}", amount, start + offset)

    yield event("seed", "A", "B", 1000, timedelta())
    yield event("forward", "B", "C", 900, timedelta(minutes=5))
    yield event("merchant", "B", "M", 50, timedelta(hours=1))
    for i, payer in enumerate(("U", "V", "W"), start=1):
        yield event(f"history-{payer}", payer, "M", 100 + i, -timedelta(days=i))
    for i, payer in enumerate(("U", "V"), start=1):
        yield event(f"purchase-{payer}", payer, "M", 100 + i, timedelta(hours=2, minutes=i))


def review(binary, graph, model, ring, seed_ids):
    request = RingSeedHints(graph.snapshot_id, ring.ring_id, seed_ids).as_afce_request(
        run_id=f"review-{ring.ring_id}", max_states=100
    )
    common = {"schema_version": "1.0.0", "graph_id": "amlsim-review-graph", "as_of": graph.as_of}
    transactions = [
        {"schema_version": "1.0.0", "dataset_id": graph.dataset_id,
         **{key: value for key, value in asdict(row).items() if value is not None}}
        for row in graph.transfers
    ]
    job = {
        "batch": transactions,
        "manifest": {
            "dataset_id": graph.dataset_id,
            "graph": dict(common, account_ids=list(graph.account_ids),
                          transaction_ids=[row["transaction_id"] for row in transactions]),
            "snapshot": dict(common, snapshot_id=graph.snapshot_id),
            "history": {"visibility": "retrospective", "model_version": model.model_version,
                        "model_cutoff": model.training_label_cutoff, "candidate_as_of": graph.as_of},
        },
        "request": request,
        "config": {"candidate": ring.as_v1_record(), "observed_at": graph.as_of,
                   "depth": 3, "gap_seconds": GAP_SECONDS, "horizon_seconds": 1200, "max_paths": 50,
                   "overlap_bps": 5000},
    }
    return review_afce_job(binary, job)


def review_afce_job(binary, job):
    check = TestCase()
    request = job["request"]
    candidate = job["config"]["candidate"]
    validate("ml/candidate-ring", candidate)
    validate("engine/afce-request", request)
    response = invoke(binary, job)
    check.assertEqual(response.returncode, 0, response.stderr)
    output = json.loads(response.stdout)
    manifest = output["manifest"]
    check.assertTrue(manifest["certified"], (request["run_id"], manifest.get("stop"), manifest.get("partitions")))
    v1 = output["v1"]
    validate("engine/afce-result", v1["result"])
    for row in v1["allocations"]:
        validate("engine/flow-allocation", row)
    for row in v1["evidence"]:
        validate("investigation/evidence", row)
    result = v1["result"]
    check.assertEqual(result["snapshot_id"], request["snapshot_id"])
    check.assertEqual(result["run_id"], request["run_id"])
    check.assertCountEqual(result["allocation_ids"], [row["allocation_id"] for row in v1["allocations"]])
    check.assertCountEqual(result["evidence_ids"], [row["evidence_id"] for row in v1["evidence"]])
    seeds = request["seed_transaction_ids"]
    if not manifest["leads"]:
        return {"status": "no_attributed_path", "seeds": seeds}
    published, = v1["evidence"]
    lead, = [lead for lead in manifest["leads"] if lead["evidence"] == published]
    transaction_ids = {row["transaction_id"] for row in job["batch"]}
    check.assertTrue(set(published["transaction_ids"]) <= transaction_ids)
    check.assertCountEqual(published["transaction_ids"], [row["transaction_id"] for row in v1["allocations"]])
    return {"seeds": seeds, "paths": lead["paths"], "evidence_id": published["evidence_id"],
            "attributed_transactions": published["transaction_ids"], **evaluate_l9(check, job, v1, lead)}


def check_planted_review(check, outcome, planted):
    check.assertEqual(outcome.get("paths"), [planted["review_path"]])
    for account, role in planted["roles"].items():
        check.assertEqual(outcome["roles"][account], role)
    for account in planted["bystanders"]:
        check.assertEqual(outcome["roles"][account], "bystander")
        check.assertEqual(outcome["outlooks"][account], "possible_bystander")
        check.assertEqual(outcome["exposure_minor"][account], 0)


def run(sample, binary, *, l10_fixture=None):
    check = TestCase()
    rows = list(background(sample))
    transactions = rows + list(plant("train", "2017-02-21"))
    for prefix in ("g1", "g2"):
        transactions.extend(plant(prefix, "2017-03-10"))

    snapshots = [
        build_transaction_snapshot(transactions, dataset_id=DATASET, snapshot_id=name, as_of=cutoff)
        for name, cutoff in (("amlsim-train", "2017-02-22T00:00:00Z"), ("amlsim-test", "2017-03-11T00:00:00Z"))
    ]
    features = [build_account_features(snapshot, currency="USD") for snapshot in snapshots]
    train, test = [build_account_graph(snapshot, batch) for snapshot, batch in zip(snapshots, features, strict=True)]
    labels = [AccountLabel(DATASET, train.snapshot_id, account, train.as_of, status) for account, status in (
        ("train-A", "confirmed_positive"), ("train-B", "confirmed_positive"),
        ("train-C", "confirmed_positive"), ("train-U", "confirmed_negative"),
        ("train-V", "confirmed_negative"), ("train-W", "confirmed_negative"),
    )]
    boundaries = SplitBoundaries("2017-02-25T00:00:00Z", "2017-03-01T00:00:00Z", "2017-03-15T00:00:00Z")
    split = build_chronological_split(features, labels, boundaries=boundaries)
    model = train_graphsage([train], split, model_version="amlsim-planted-v1", config=GraphSAGEConfig(embedding_dim=4))
    handoff = prepare_worker_handoff(model, test, max_forward_gap_seconds=GAP_SECONDS)

    truth = json.loads(TRUTH.read_text(encoding="utf-8"))["rings"]
    print(json.dumps({"background_transactions": len(rows), "total_transactions": len(transactions),
                      "test_accounts": len(test.account_ids), "candidate_count": len(handoff.candidates)}))
    recovered_ids = set()
    recovered = 0
    detected_paths = 0
    control_roles = control_bystanders = 0
    rings = []
    for planted in truth:
        members = set(planted["members"])
        def overlap(candidate):
            found = set(candidate.ring.account_ids)
            return len(members & found) / len(members | found)

        remaining = [candidate for candidate in handoff.candidates if candidate.ring.ring_id not in recovered_ids]
        best = max(remaining, key=overlap, default=None)
        report = {"planted_ring": planted["id"], "jaccard": overlap(best) if best else 0.0}
        if best is not None:
            report["detected_members"] = best.ring.account_ids
            report["detected_score"] = best.ring.score
            if report["jaccard"] >= 0.5:
                recovered_ids.add(best.ring.ring_id)
                recovered += 1
                report["detected_l9"] = review(binary, test, model, best.ring, best.hints.seed_transaction_ids)
                check_planted_review(check, report["detected_l9"], planted)
                detected_paths += 1

        known_members = tuple(sorted(members.union(planted["bystanders"])))
        # The control supplies a known review neighborhood and a known observed seed.
        control = CandidateRing("control-" + planted["id"], test.snapshot_id, known_members, 0.0)
        outcome = review(binary, test, model, control, (planted["review_seed"],))
        report["known_membership_l9"] = outcome
        check_planted_review(check, outcome, planted)
        control_roles += len(planted["roles"])
        control_bystanders += len(planted["bystanders"])
        print(json.dumps(report))
        rings.append(report)
    summary = {
        "ring_recovery": recovered, "planted_rings": len(truth), "jaccard_threshold": 0.5,
        "matched_candidates_with_attributed_paths": detected_paths,
        "verified_control_roles": control_roles, "verified_control_bystanders": control_bystanders,
    }
    print(json.dumps(summary))
    check.assertEqual(recovered, len(truth), "Some planted rings had no qualifying candidate")
    if l10_fixture is not None:
        from l10_fixture import build_l10_fixture

        fixture = build_l10_fixture(handoff)
        with l10_fixture.open("x", encoding="utf-8") as output:
            json.dump(fixture, output, indent=2, allow_nan=False)
            output.write("\n")
        print(f"Wrote proposed L10 fixture to {l10_fixture}")
    return {"summary": summary, "rings": rings}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample_tx_csv", type=Path)
    parser.add_argument("native_cli", type=Path)
    parser.add_argument("--l10-fixture", type=Path, help="Write proposed hard-link cases to a new JSON file")
    args = parser.parse_args()
    run(args.sample_tx_csv.resolve(strict=True), args.native_cli.resolve(strict=True), l10_fixture=args.l10_fixture)
