"""Export checked worker and React examples using the existing synthetic fixtures."""

import argparse
import json
from pathlib import Path
from unittest import TestCase

from run_afce_fixture import run_checks, validate
from run_combined_case_alert import run as run_combined_case


def build_react_example(source):
    primary = source["candidate"]
    request = source["afce_request"]
    v1 = source["afce_response"]["v1"]
    explanation = source["explanation"]
    case = {"schema_version": "1.0.0", "case_id": explanation["case_id"],
            "ring_ids": source["operation"]["ring_ids"], "evidence_ids": explanation["evidence_ids"],
            "status": "open"}
    evidence_transactions = {tx_id for row in v1["evidence"] for tx_id in row["transaction_ids"]}
    feedback = [
        {"schema_version": "1.0.0", "case_id": case["case_id"], "decision": decision,
         "reviewer_id": "fixture-reviewer", "reviewed_at": source["snapshot"]["as_of"]}
        for decision in ("approve", "clear")
    ]
    return {
        "dataset_id": source["dataset_id"], "case": case, "explanation": explanation,
        "selected_ring_id": primary["ring_id"], "selected_snapshot_id": primary["snapshot_id"],
        "snapshots": source["snapshots"], "candidates": source["candidates"],
        "roles": source["role_records"], "assessments": source["assessment_records"],
        "afce_request": request, "afce_result": v1["result"], "allocations": v1["allocations"],
        "afce_evidence": v1["evidence"],
        "observed_transfers": [row for row in source["transactions"] if row["transaction_id"] in evidence_transactions],
        "operation": source["operation"], "operation_links": source["operation_links"],
        "identifier_associations": source["identifier_associations"],
        "timeline": source["timeline"], "emergence": source["emergence"],
        "lineage_ring_ids": source["lineage_ring_ids"], "feedback_examples": feedback,
    }


def validate_react_example(example):
    check = TestCase()
    case, explanation = example["case"], example["explanation"]
    operation, timeline, emergence = example["operation"], example["timeline"], example["emergence"]
    request, result = example["afce_request"], example["afce_result"]
    for schema, record in (
        ("investigation/case", case), ("investigation/explanation", explanation),
        ("intelligence/operation", operation), ("intelligence/timeline", timeline),
        ("intelligence/emergence", emergence), ("engine/afce-request", request), ("engine/afce-result", result),
    ):
        validate(schema, record)
    for key, schema in (
        ("snapshots", "domain/snapshot"), ("candidates", "ml/candidate-ring"),
        ("roles", "intelligence/account-role"), ("assessments", "intelligence/bystander-assessment"),
        ("allocations", "engine/flow-allocation"), ("afce_evidence", "investigation/evidence"),
        ("observed_transfers", "domain/transaction"), ("operation_links", "intelligence/network-link"),
        ("feedback_examples", "investigation/feedback"),
    ):
        for row in example[key]:
            validate(schema, row)

    snapshot_id, ring_id = example["selected_snapshot_id"], example["selected_ring_id"]
    rings = {(row["snapshot_id"], row["ring_id"]): row for row in example["candidates"]}
    check.assertEqual(len(rings), len(example["candidates"]))
    primary = rings[snapshot_id, ring_id]
    check.assertEqual((request["snapshot_id"], request["ring_id"]), (snapshot_id, ring_id))
    check.assertEqual((result["snapshot_id"], result["run_id"]), (snapshot_id, request["run_id"]))
    check.assertCountEqual([row["account_id"] for row in example["roles"]], primary["account_ids"])
    check.assertCountEqual([row["account_id"] for row in example["assessments"]], primary["account_ids"])
    for row in example["roles"]:
        check.assertEqual((row["snapshot_id"], row["ring_id"]), (snapshot_id, ring_id))
    for row in example["assessments"]:
        check.assertEqual(row["run_id"], request["run_id"])
        check.assertCountEqual(row["evidence_ids"], result["evidence_ids"])

    check.assertCountEqual(result["evidence_ids"], [row["evidence_id"] for row in example["afce_evidence"]])
    check.assertCountEqual(result["allocation_ids"], [row["allocation_id"] for row in example["allocations"]])
    transfers = {row["transaction_id"] for row in example["observed_transfers"]}
    check.assertTrue(set(request["seed_transaction_ids"]) <= transfers)
    for row in example["afce_evidence"]:
        check.assertEqual(row["run_id"], request["run_id"])
        check.assertTrue(set(row["transaction_ids"]) <= transfers)
    for row in example["allocations"]:
        check.assertEqual(row["run_id"], request["run_id"])
        check.assertIn(row["transaction_id"], transfers)

    check.assertIn(ring_id, case["ring_ids"])
    check.assertCountEqual(operation["ring_ids"], case["ring_ids"])
    for member_id in operation["ring_ids"]:
        check.assertIn((snapshot_id, member_id), rings)
    link, = example["operation_links"]
    check.assertCountEqual((link["source_ring_id"], link["target_ring_id"]), operation["ring_ids"])
    check.assertCountEqual(link["evidence_ids"], operation["evidence_ids"])
    check.assertCountEqual(operation["evidence_ids"], [row["evidence_id"] for row in example["identifier_associations"]])
    linked_accounts = {row["account_id"] for row in example["identifier_associations"]}
    for member_id in operation["ring_ids"]:
        check.assertTrue(linked_accounts.intersection(rings[snapshot_id, member_id]["account_ids"]))
    check.assertEqual(explanation["case_id"], case["case_id"])
    check.assertCountEqual(case["evidence_ids"], explanation["evidence_ids"])
    check.assertCountEqual(explanation["evidence_ids"], [*result["evidence_ids"], *operation["evidence_ids"]])

    ordered_snapshots = timeline["snapshot_ids"]
    snapshots = {row["snapshot_id"]: row for row in example["snapshots"]}
    lineage = example["lineage_ring_ids"]
    check.assertCountEqual(snapshots, ordered_snapshots)
    check.assertCountEqual(lineage, ordered_snapshots)
    for week_id in ordered_snapshots:
        check.assertIn((week_id, lineage[week_id]), rings)
    cutoffs = [snapshots[week_id]["as_of"] for week_id in ordered_snapshots]
    check.assertTrue(all(left < right for left, right in zip(cutoffs, cutoffs[1:])))
    check.assertEqual(lineage[snapshot_id], ring_id)
    check.assertEqual(lineage[ordered_snapshots[0]], timeline["ring_id"])
    check.assertEqual(emergence["ring_id"], timeline["ring_id"])
    check.assertIn(emergence["estimated_at"], cutoffs)
    check.assertGreaterEqual(emergence["detected_at"], emergence["estimated_at"])
    check.assertCountEqual([row["decision"] for row in example["feedback_examples"]], ["approve", "clear"])
    for row in example["feedback_examples"]:
        check.assertEqual(row["case_id"], case["case_id"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native_cli", type=Path)
    parser.add_argument("output", type=Path, help="New local JSON file for the two checked examples")
    args = parser.parse_args()
    binary = args.native_cli.resolve(strict=True)
    worker = run_checks(binary, with_l9=True)
    react = build_react_example(run_combined_case(binary, report=None))
    validate_react_example(react)
    output = json.dumps({"mode": "synthetic_integration_handoff", "worker": worker, "react": react},
                        indent=2, allow_nan=False)
    with args.output.open("x", encoding="utf-8") as handle:
        handle.write(output + "\n")
    print(f"Validated {len(worker['runs'])} worker snapshots and the ring, operation, and timeline joins for "
          f"{react['case']['case_id']}. Wrote {args.output}")


if __name__ == "__main__":
    main()
