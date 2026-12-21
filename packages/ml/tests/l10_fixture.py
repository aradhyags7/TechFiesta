"""Build a proposed L10 hard-link test fixture from detected synthetic rings."""

from datetime import datetime, timedelta
from unittest import TestCase

from run_afce_fixture import validate


def build_l10_fixture(handoff):
    check = TestCase()
    rings = []
    linked_accounts = ("g1-A", "g2-A")
    for account_id in linked_accounts:
        ring, = [candidate.ring for candidate in handoff.candidates if account_id in candidate.ring.account_ids]
        record = ring.as_v1_record()
        validate("ml/candidate-ring", record)
        check.assertEqual(record["snapshot_id"], handoff.snapshot_id)
        rings.append(record)
    control = next(
        candidate.ring for candidate in handoff.candidates
        if not set(candidate.ring.account_ids).intersection(linked_accounts)
    )
    control_record = control.as_v1_record()
    validate("ml/candidate-ring", control_record)
    check.assertEqual(control_record["snapshot_id"], handoff.snapshot_id)
    rings.append(control_record)
    accounts = (*linked_accounts, control.account_ids[0])
    check.assertEqual(len({ring["ring_id"] for ring in rings}), 3)
    linked_ids = [ring["ring_id"] for ring in rings[:2]]

    def observation(account_id, kind, value, evidence_id, available_at=handoff.as_of):
        return {"account_id": account_id, "kind": kind, "value": value,
                "evidence_id": evidence_id, "available_at": available_at}

    cases = []
    for kind in ("address", "pin", "customer"):
        evidence_ids = [f"fixture-{kind}-1", f"fixture-{kind}-2"]
        observations = [
            observation(account_id, kind, f"fixture-shared-{kind}", evidence_id)
            for account_id, evidence_id in zip(accounts[:2], evidence_ids, strict=True)
        ]
        observations.append(observation(accounts[2], kind, f"fixture-distinct-{kind}", f"fixture-{kind}-3"))
        link = {"schema_version": "1.0.0", "source_ring_id": linked_ids[0], "target_ring_id": linked_ids[1],
                "kind": "shared_identifier", "evidence_ids": evidence_ids}
        operation = {"schema_version": "1.0.0", "operation_id": f"fixture-operation-{kind}",
                     "ring_ids": linked_ids, "evidence_ids": evidence_ids}
        validate("intelligence/network-link", link)
        validate("intelligence/operation", operation)
        cases.append({"case": f"shared_{kind}", "observations": observations,
                      "expected_links": [link], "expected_operations": [operation]})

    later = (datetime.fromisoformat(handoff.as_of) + timedelta(days=1)).isoformat().replace("+00:00", "Z")
    cases.extend((
        {"case": "cross_type_collision", "observations": [
            observation(accounts[0], "address", "fixture-same-token", "fixture-cross-1"),
            observation(accounts[1], "pin", "fixture-same-token", "fixture-cross-2"),
        ], "expected_links": [], "expected_operations": []},
        {"case": "identifier_available_after_cutoff", "observations": [
            observation(accounts[0], "customer", "fixture-late-shared", "fixture-late-1"),
            observation(accounts[1], "customer", "fixture-late-shared", "fixture-late-2", later),
        ], "expected_links": [], "expected_operations": []},
    ))
    return {
        "mode": "proposed_synthetic_l10_fixture", "dataset_id": handoff.dataset_id,
        "snapshot_id": handoff.snapshot_id, "as_of": handoff.as_of, "candidates": rings, "cases": cases,
    }
