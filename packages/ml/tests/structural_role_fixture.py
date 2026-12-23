"""Isolated branching-flow controls for native AFCE and Spectra/Aegis."""

from datetime import datetime, timedelta, timezone
from unittest import TestCase

from run_amlsim_validation import review_afce_job, utc


# Each tuple is (source, destination, integer minor units, minute offset).
ROLE_TRANSFERS = {
    "collector": [
        ("S", "A", 2, 0), ("A", "B", 1, 6), ("A", "C", 1, 6), ("C", "B", 1, 7),
    ],
    "distributor": [
        ("S", "B", 2, 0), ("B", "C", 1, 6), ("B", "D", 1, 6),
    ],
    "consolidator": [
        ("S", "A", 2, 0), ("A", "C", 1, 6), ("A", "D", 1, 6),
        ("C", "B", 1, 7), ("D", "B", 1, 7),
    ],
    "coordinator": [
        ("S", "A", 2, 0), ("A", "C", 1, 9), ("A", "D", 1, 9),
        ("C", "E", 1, 10), ("D", "E", 1, 10), ("E", "B", 2, 11),
        ("B", "F", 2, 17), ("F", "G", 1, 18), ("F", "H", 1, 18),
    ],
}


def run_structural_roles(binary):
    check = TestCase()
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    cutoff = utc(start + timedelta(hours=1))
    results = {}
    for expected_role, edges in ROLE_TRANSFERS.items():
        with check.subTest(role=expected_role):
            # Treat each topology as a known ring so discovery cannot influence the role check.
            schema = {"schema_version": "1.0.0"}
            snapshot = {**schema, "as_of": cutoff, "snapshot_id": f"roles-{expected_role}",
                        "graph_id": f"graph-roles-{expected_role}"}
            accounts = sorted({account for source, destination, _, _ in edges for account in (source, destination)})
            transactions = [
                {**schema, "dataset_id": "structural-role-controls", "transaction_id": f"{expected_role}-{index}",
                 "source_account_id": source, "destination_account_id": destination, "amount_minor": amount,
                 "currency": "USD", "timestamp": utc(start + timedelta(minutes=minute))}
                for index, (source, destination, amount, minute) in enumerate(edges)
            ]
            tx_ids = [row["transaction_id"] for row in transactions]
            graph = {**schema, "graph_id": snapshot["graph_id"], "as_of": cutoff,
                     "account_ids": accounts, "transaction_ids": tx_ids}
            candidate = {**schema, "snapshot_id": snapshot["snapshot_id"], "ring_id": f"ring-{expected_role}",
                         "account_ids": [account for account in accounts if account != "S"], "score": 0.0}
            request = {**schema, "run_id": f"control-{expected_role}", "snapshot_id": snapshot["snapshot_id"],
                       "ring_id": candidate["ring_id"], "seed_transaction_ids": tx_ids[:1], "max_states": 5000}
            outcome = review_afce_job(binary, {
                "batch": transactions,
                "manifest": {"dataset_id": "structural-role-controls", "graph": graph,
                             "snapshot": snapshot},
                "request": request,
                "config": {"candidate": candidate, "observed_at": cutoff, "depth": 8, "gap_seconds": 600,
                           "horizon_seconds": 3600, "max_paths": 50, "overlap_bps": 5000},
            })
            check.assertTrue(outcome.get("paths"), outcome)
            check.assertCountEqual(outcome["attributed_transactions"], tx_ids)
            check.assertEqual(outcome["roles"]["B"], expected_role, outcome)
            check.assertGreater(outcome["exposure_minor"]["B"], 0)
            results[expected_role] = {"account_id": "B", **outcome}
    return results
