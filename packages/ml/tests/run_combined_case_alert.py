"""Replay one synthetic case through native AFCE, Nexus, Chronos, and L7."""

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path
from unittest import TestCase

from run_afce_fixture import evaluate_l9, invoke, validate
from run_weekly_replay import build_timeline, utc, weekly_inputs
from stratum_intelligence.nexus.pipeline import replay_fixture
from stratum_ml.explainability.alert import EmergenceAlertContext, OperationAlertContext, render_alert


def run(binary, report):
    check = TestCase()
    transactions, snapshots, candidates = weekly_inputs("early", 4)
    _, chronos = build_timeline(transactions, snapshots, candidates, check)
    snapshot, candidate = snapshots[-1], candidates[-1]
    peer = dict(candidate, ring_id="peer-ring", account_ids=["D", "E"])
    graph = {
        "schema_version": "1.0.0", "graph_id": snapshot["graph_id"], "as_of": snapshot["as_of"],
        "account_ids": [*candidate["account_ids"], *peer["account_ids"]],
        "transaction_ids": [row["transaction_id"] for row in transactions],
    }
    associations = [
        {"account_id": account, "kind": "contact", "namespace": "fixture-contact",
         "identifier_id": "opaque-shared-contact", "evidence_id": f"fixture-contact-{account}",
         "observed_at": snapshot["as_of"], "verified_at": snapshot["as_of"]}
        for account in ("A", "D")
    ]
    payload = {
        "snapshot": snapshot, "graph": graph, "candidate_rings": [candidate, peer],
        "transactions": transactions, "identifier_associations": associations,
    }
    nexus = replay_fixture(payload)
    operation, = nexus.operation_records()
    links = nexus.network_link_records()
    check.assertCountEqual(operation["ring_ids"], [candidate["ring_id"], peer["ring_id"]])
    check.assertEqual(len(links), 1)
    link, = links
    check.assertEqual(link["kind"], "shared_identifier")
    check.assertCountEqual(operation["evidence_ids"], [row["evidence_id"] for row in associations])
    check.assertCountEqual(link["evidence_ids"], operation["evidence_ids"])
    later = utc(datetime.fromisoformat(snapshot["as_of"]) + timedelta(hours=1))
    late = replay_fixture(dict(payload, identifier_associations=[
        associations[0], dict(associations[1], verified_at=later),
    ]))
    check.assertFalse(late.network_link_records())
    check.assertFalse(late.operation_records())
    emergence, = chronos.emergence_records()
    timeline = chronos.timeline_record()
    lineage = {
        tracked.ref.snapshot_id: tracked.ref.ring_id
        for step in chronos.lineage for tracked in step.communities if tracked.identity == chronos.identity
    }

    request = {"schema_version": "1.0.0", "run_id": "weekly-alert-run", "snapshot_id": snapshot["snapshot_id"],
               "ring_id": candidate["ring_id"], "seed_transaction_ids": ["early-04-planted-0"], "max_states": 100}
    job = {
        "batch": transactions, "manifest": {"dataset_id": transactions[0]["dataset_id"], "graph": graph,
                                             "snapshot": snapshot},
        "request": request, "config": {"candidate": candidate, "observed_at": snapshot["as_of"],
                                       "depth": 2, "gap_seconds": 60, "horizon_seconds": 120,
                                       "max_paths": 10, "overlap_bps": 5000},
    }
    process = invoke(binary, job)
    check.assertEqual(process.returncode, 0, process.stderr)
    response = json.loads(process.stdout)
    check.assertTrue(response["manifest"]["certified"])
    lead, = response["manifest"]["leads"]
    l9 = evaluate_l9(check, job, response["v1"], lead, include_records=True)
    alert = render_alert(
        "case-weekly-early", candidate, response,
        operation_context=OperationAlertContext(
            snapshot["snapshot_id"], operation, links,
            {row["evidence_id"]: row["verified_at"] for row in associations},
        ),
        emergence_context=EmergenceAlertContext(timeline, emergence, lineage),
    )
    for name, record in (
        ("intelligence/operation", operation), ("intelligence/network-link", link),
        ("intelligence/timeline", timeline), ("intelligence/emergence", emergence),
        ("investigation/explanation", alert),
    ):
        validate(name, record)
    check.assertCountEqual(alert["evidence_ids"], [*response["v1"]["result"]["evidence_ids"], *operation["evidence_ids"]])
    for expected in ("1,000 USD minor units at source", "early-04-planted-0 → early-04-planted-1",
                     "2-ring operation", "2026-02-09T00:00:00Z", "2026-02-16T01:00:00Z"):
        check.assertIn(expected, alert["text"])
    result = {"mode": "synthetic_combined_case", "candidate": candidate, "snapshot": snapshot,
              "dataset_id": transactions[0]["dataset_id"], "snapshots": snapshots,
              "transactions": transactions,
              "candidates": [*candidates, peer], "role_records": l9["role_records"],
              "assessment_records": l9["assessment_records"],
              "operation": operation, "operation_links": links, "identifier_associations": associations,
              "timeline": timeline, "emergence": emergence, "lineage_ring_ids": lineage,
              "afce_request": request, "afce_response": response, "explanation": alert}
    print(json.dumps(alert, ensure_ascii=True))
    if report is not None:
        with report.open("x", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2, allow_nan=False)
            handle.write("\n")
        print(f"Wrote combined case report to {report}")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native_cli", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    run(args.native_cli.resolve(strict=True), args.report)
