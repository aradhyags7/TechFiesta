"""Smoke-test the synthetic ML handoff against a built native AFCE CLI."""

import argparse
import hashlib
import json
import subprocess
from dataclasses import asdict
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from unittest import TestCase

from jsonschema import Draft202012Validator

from stratum_ml.explainability.alert import render_alert
from stratum_ml.graphs.account_graph import build_account_graph
from stratum_ml.training.split import build_chronological_split
from synthetic_split_fixture import FIXTURES, load_chronological_fixture, load_snapshot_fixture


SCHEMAS = Path(__file__).resolve().parents[3] / "contracts/schemas/v1"


def validate(name, record):
    schema = json.loads((SCHEMAS / f"{name}.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER).validate(record)


def evaluate_l9(check, job, v1, lead, *, include_records=False):
    """Feed one native witness into Mayur's Spectra and Aegis fixture entry points."""
    from stratum_intelligence.aegis.pipeline import run_aegis
    from stratum_intelligence.spectra.pipeline import run_spectra
    from stratum_intelligence.spectra.temporal import HoldingLink, collect_holding_samples

    request = job["request"]
    check.assertCountEqual(lead["allocations"], v1["allocations"])
    allocation_ids = {row["transaction_id"]: row["allocation_id"] for row in v1["allocations"]}
    links = [
        HoldingLink(request["run_id"], allocation_ids[edge["from"]], allocation_ids[edge["to"]], edge["amount_minor"])
        for edge in lead["support"]["transitions"]
    ]
    spectra = run_spectra({
        "candidate_ring": job["config"]["candidate"],
        "snapshot": job["manifest"]["snapshot"],
        "graph": job["manifest"]["graph"],
        "transactions": job["batch"],
        "requests": [request],
        "results": [v1["result"]],
        "allocations": v1["allocations"],
    }, holding_links=links)
    samples = collect_holding_samples(spectra.inputs, holding_links=links)
    check.assertEqual(spectra.inputs.candidate_score, job["config"]["candidate"]["score"])

    roles = spectra.account_roles()
    members = job["config"]["candidate"]["account_ids"]
    check.assertCountEqual([row["account_id"] for row in roles], members)
    for role in roles:
        validate("intelligence/account-role", role)
        check.assertEqual((role["ring_id"], role["snapshot_id"]), (request["ring_id"], request["snapshot_id"]))
    aegis = run_aegis(spectra)
    assessments = aegis.bystander_assessments()
    check.assertCountEqual([row["account_id"] for row in assessments], members)
    for assessment in assessments:
        validate("intelligence/bystander-assessment", assessment)
        check.assertEqual(assessment["run_id"], request["run_id"])
        check.assertCountEqual(assessment["evidence_ids"], v1["result"]["evidence_ids"])
        check.assertTrue(assessment["review_required"])
    roles_by_account = {row["account_id"]: row["role"] for row in roles}
    outlooks = {item.exposure.account_id: item.outlook for item in aegis.assessments}
    summary = {
        "roles": roles_by_account,
        "outlooks": outlooks,
        "exposure_minor": {row["account_id"]: row["exposure_minor"] for row in assessments},
        "holding_samples": [
            [row.account_id, row.currency, float(row.elapsed_seconds), row.link.amount_minor] for row in samples
        ],
    }
    if include_records:
        summary.update(role_records=roles, assessment_records=assessments)
    return summary


def check_l9(check, job, v1, lead):
    summary = evaluate_l9(check, job, v1, lead, include_records=True)
    check.assertEqual(summary["holding_samples"], [["B", "INR", 300, 900]])
    check.assertEqual(summary["roles"]["B"], "pass_through")
    check.assertEqual(summary["outlooks"]["B"], "possible_participant")
    return summary


def run_checks(binary: Path, *, with_l9: bool = False, report_path: Path | None = None) -> dict:
    from stratum_ml.inference.handoff import prepare_worker_handoff
    from stratum_ml.training.graphsage import GraphSAGEConfig, train_graphsage

    snapshots, features, _ = load_snapshot_fixture()
    _, labels, boundaries = load_chronological_fixture()
    split = build_chronological_split(features, labels, boundaries=boundaries)
    graphs = [build_account_graph(snapshot, batch) for snapshot, batch in zip(snapshots, features, strict=True)]
    model = train_graphsage(
        graphs[:1], split, model_version="graphsage-fixture-v1", config=GraphSAGEConfig(embedding_dim=4)
    )
    observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    check = TestCase()
    runs = []
    for graph in graphs[1:]:
        handoff = prepare_worker_handoff(model, graph)
        candidate_handoff, = handoff.candidates
        ring, hint = candidate_handoff.ring, candidate_handoff.hints
        request = hint.as_afce_request(run_id=f"fixture-{graph.snapshot_id}", max_states=100)
        candidate = ring.as_v1_record()
        transactions = [
            {"schema_version": "1.0.0", "dataset_id": graph.dataset_id,
             **{key: value for key, value in asdict(transfer).items() if value is not None}}
            for transfer in graph.transfers
        ]
        graph_id = f"graph-{graph.snapshot_id}"
        common = {"schema_version": "1.0.0", "graph_id": graph_id, "as_of": graph.as_of}
        ledger_graph = dict(common, account_ids=list(graph.account_ids),
                            transaction_ids=[row["transaction_id"] for row in transactions])
        snapshot = dict(common, snapshot_id=graph.snapshot_id)
        job = {
            "batch": transactions,
            "manifest": {
                "dataset_id": graph.dataset_id,
                "graph": ledger_graph,
                "snapshot": snapshot,
                "history": {
                    "visibility": "retrospective", "model_version": handoff.model_version,
                    "model_cutoff": handoff.training_label_cutoff, "candidate_as_of": handoff.as_of,
                },
            },
            "request": request,
            "config": {
                "candidate": candidate, "observed_at": observed_at, "depth": 3,
                "gap_seconds": 600, "horizon_seconds": 1200, "max_paths": 50, "overlap_bps": 5000,
            },
        }
        validate("ml/inference-result", handoff.inference_result)
        check.assertEqual(handoff.inference_result["snapshot_id"], snapshot["snapshot_id"])
        check.assertEqual(handoff.inference_result["model_version"], handoff.model_version)
        check.assertEqual(handoff.inference_result["score_ids"], [row["score_id"] for row in handoff.risk_scores])
        check.assertEqual(tuple(row["account_id"] for row in handoff.risk_scores), graph.account_ids)
        check.assertEqual(tuple(row["account_id"] for row in handoff.embeddings), graph.account_ids)
        for row in handoff.risk_scores:
            validate("ml/risk-score", row)
            check.assertEqual((row["model_version"], row["as_of"]), (handoff.model_version, snapshot["as_of"]))
        for row in handoff.embeddings:
            validate("ml/embedding", row)
            check.assertEqual(row["model_version"], handoff.model_version)
        validate("ml/candidate-ring", candidate)
        validate("engine/afce-request", request)
        validate("domain/graph", ledger_graph)
        validate("domain/snapshot", snapshot)
        for transaction in transactions:
            validate("domain/transaction", transaction)

        process = invoke(binary, job)
        check.assertEqual(process.returncode, 0, process.stderr)
        response = json.loads(process.stdout)
        manifest = response["manifest"]
        context = manifest["context"]
        for key in ("ring_id", "run_id", "snapshot_id", "seed_transaction_ids"):
            check.assertEqual(context[key], request[key])
        check.assertEqual(context["candidate_score"], ring.score)
        check.assertEqual(context["history"]["visibility"], "retrospective")
        check.assertTrue(manifest["certified"])
        lead, = manifest["leads"]
        path = ["L2-TX-01", "L2-TX-02"]
        check.assertEqual(lead["paths"], [[path, 900]])
        check.assertEqual(lead["source_minor"], "900")

        v1 = response["v1"]
        result = v1["result"]
        validate("engine/afce-result", result)
        validate("engine/search-metrics", v1["metrics"])
        check.assertFalse(result["budget_exhausted"])
        check.assertEqual((result["run_id"], result["snapshot_id"]), (request["run_id"], graph.snapshot_id))
        check.assertCountEqual(result["allocation_ids"], [row["allocation_id"] for row in v1["allocations"]])
        check.assertCountEqual(result["evidence_ids"], [row["evidence_id"] for row in v1["evidence"]])
        check.assertCountEqual([row["transaction_id"] for row in v1["allocations"]], path)
        for allocation in v1["allocations"]:
            validate("engine/flow-allocation", allocation)
            check.assertEqual((allocation["run_id"], allocation["amount_minor"], allocation["currency"]),
                              (request["run_id"], 900, "INR"))
        evidence, = v1["evidence"]
        validate("investigation/evidence", evidence)
        check.assertEqual(evidence["run_id"], request["run_id"])
        check.assertCountEqual(evidence["transaction_ids"], path)

        bad_request = dict(request, seed_transaction_ids=["missing-fixture-seed"])
        rejected = invoke(binary, dict(job, request=bad_request))
        check.assertEqual(rejected.returncode, 1)
        check.assertEqual(json.loads(rejected.stderr), {"error": "unknown_seed"})
        summary = {
            "snapshot_id": graph.snapshot_id, "risk_scores": len(handoff.risk_scores),
            "embeddings": len(handoff.embeddings), "candidates": len(handoff.candidates), "ring_score": ring.score,
            "stop": manifest["stop"], "certified": manifest["certified"],
            "path": path, "source_minor": int(lead["source_minor"]), "currency": "INR",
            "allocation_count": len(v1["allocations"]), "evidence_count": len(v1["evidence"]),
            "rejected_unknown_seed": True,
        }
        roles, assessments = (), ()
        if with_l9:
            summary["l9"] = check_l9(check, job, v1, lead)
            roles = summary["l9"].pop("role_records")
            assessments = summary["l9"].pop("assessment_records")
        alert = render_alert(f"case-{graph.snapshot_id}", candidate, response, roles=roles, assessments=assessments)
        validate("investigation/explanation", alert)
        check.assertEqual(alert["evidence_ids"], v1["result"]["evidence_ids"])
        check.assertIn("900 INR minor units at source", alert["text"])
        if with_l9:
            check.assertIn("Spectra proposed pass through for B.", alert["text"])
        summary["alert"] = alert
        runs.append({
            "summary": summary,
            "snapshot": snapshot,
            "currency": handoff.currency,
            "inference_result": handoff.inference_result,
            "risk_scores": handoff.risk_scores,
            "embeddings": handoff.embeddings,
            "candidate": candidate,
            "afce_request": request,
            "afce_response": response,
        })
        print(json.dumps(summary))

    report = {
        "mode": "synthetic_fixture",
        "dataset_id": split.dataset_id,
        "feature_version": split.feature_version,
        "model_version": model.model_version,
        "model_config": asdict(model.config),
        "boundaries": asdict(split.boundaries),
        "observed_at": observed_at,
        "fixture_sha256": {
            name: file_sha256(FIXTURES / name)
            for name in ("chronological_split.json", "chronological_labels.json")
        },
        "native_cli_sha256": file_sha256(binary),
        "library_versions": {name: version(name) for name in ("torch", "torch-geometric", "igraph", "leidenalg")},
        "runs": runs,
    }
    if report_path is not None:
        # Serialize first and create a new file only after every fixture check passed.
        payload = json.dumps(report, indent=2, allow_nan=False) + "\n"
        with report_path.open("x", encoding="utf-8") as handle:
            handle.write(payload)
        print(f"Wrote synthetic handoff report to {report_path}")
    return report


def file_sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def invoke(binary: Path, job: dict) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(binary), "afce"], input=json.dumps(job), capture_output=True, encoding="utf-8", timeout=30)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native_cli", type=Path, help="Path to the built stratum-cli executable")
    parser.add_argument("--l9", action="store_true", help="Run Spectra and Aegis from Mayur's checkout")
    parser.add_argument("--report", type=Path, help="Write a new local JSON report after all checks pass")
    args = parser.parse_args()
    run_checks(args.native_cli.resolve(strict=True), with_l9=args.l9, report_path=args.report)
