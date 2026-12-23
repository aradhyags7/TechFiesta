from dataclasses import replace

import pytest

from stratum_intelligence.nexus.network_links import build_observed_links
from stratum_intelligence.nexus.shared_entities import IdentifierAssociation, build_shared_links


SNAPSHOT = "2026-01-01T10:05:00Z"
TRANSFER_TIME = "2026-01-01T10:01:00Z"
EVIDENCE_TIME = "2026-01-01T10:02:00Z"


def _payment(transaction_id, sender, recipient):
    return {
        "schema_version": "1.0.0", "transaction_id": transaction_id, "dataset_id": "synthetic",
        "source_account_id": sender, "destination_account_id": recipient,
        "timestamp": TRANSFER_TIME, "amount_minor": 100, "currency": "INR",
    }


@pytest.fixture
def network():
    return build_observed_links(
        snapshot={
            "schema_version": "1.0.0", "snapshot_id": "snap", "graph_id": "graph", "as_of": SNAPSHOT,
        },
        graph={
            "schema_version": "1.0.0", "graph_id": "graph", "as_of": SNAPSHOT,
            "account_ids": ["A", "B", "C", "D", "X"],
            "transaction_ids": ["tx-direct", "tx-context"],
        },
        candidate_rings=[
            {"schema_version": "1.0.0", "snapshot_id": "snap", "ring_id": name,
             "account_ids": accounts, "score": 0.6}
            for name, accounts in [("beta", ["B", "X"]), ("gamma", ["C"]), ("alpha", ["A", "X"])]
        ],
        transactions=[_payment("tx-direct", "A", "B"), _payment("tx-context", "C", "D")],
    )


def _association(account_id, *, kind="device", namespace="synthetic-issuer", key="opaque-id"):
    return IdentifierAssociation(
        account_id, kind, namespace, key, f"ev-identifier-{account_id}", TRANSFER_TIME, EVIDENCE_TIME,
    )


def _request(run_id, ring_id):
    return {
        "schema_version": "1.0.0", "run_id": run_id, "ring_id": ring_id, "snapshot_id": "snap",
        "seed_transaction_ids": ["tx-direct"], "max_states": 100,
    }


def _evidence(evidence_id, run_id, *, transaction_id="tx-context", at=EVIDENCE_TIME):
    return {
        "schema_version": "1.0.0", "evidence_id": evidence_id, "run_id": run_id,
        "observed_at": at, "transaction_ids": [transaction_id],
    }


def test_shared_account_produces_one_undirected_link_and_retains_direct_evidence_separately(network):
    link, = build_shared_links(network)
    assert (link.source_ring_id, link.target_ring_id) == ("alpha", "beta")
    assert link.shared_account_ids == ("X",)
    assert link.identifiers == link.transactions == ()
    assert network.links[0].transaction_ids == ("tx-direct",)


def test_verified_identifier_requires_distinct_account_associations_and_deduplicates_repeats(network):
    left, right = _association("A"), _association("B")
    shared_account_only = _association("X", key="shared-membership-only")
    link, = build_shared_links(
        network, identifier_associations=[right, shared_account_only, left, right],
    )
    identifier, = link.identifiers
    assert (identifier.kind, identifier.namespace, identifier.identifier_id) == (
        "device", "synthetic-issuer", "opaque-id",
    )
    assert identifier.source_associations == (left,)
    assert identifier.target_associations == (right,)
    assert link.shared_account_ids == ("X",)


def test_weak_unverified_future_and_cross_namespace_tokens_do_not_create_identifier_links(network):
    left, right = _association("A"), _association("B")
    variations = [
        (_association("A", kind="branch"), _association("B", kind="branch")),
        (_association("A", kind="postal_code"), _association("B", kind="postal_code")),
        (left, replace(right, verified_at=None)),
        (left, replace(right, verified_at="2026-01-01T10:05:00.0000001Z")),
        (left, replace(right, namespace="different-issuer")),
        (left, replace(right, kind="contact")),
    ]
    for associations in variations:
        assert build_shared_links(network, identifier_associations=associations) == build_shared_links(network)
    exact = replace(right, verified_at=SNAPSHOT)
    assert build_shared_links(network, identifier_associations=[left, exact])[0].identifiers
    with pytest.raises(ValueError, match="verification precedes"):
        build_shared_links(
            network, identifier_associations=[replace(left, verified_at="2026-01-01T10:00:00Z")],
        )


def test_shared_transaction_uses_evidence_from_both_rings_and_keeps_alternative_runs(network):
    requests = [
        _request("run-a2", "alpha"), _request("run-b", "beta"), _request("run-a1", "alpha"),
    ]
    evidence = [
        _evidence("ev-a2", "run-a2"), _evidence("ev-b", "run-b"), _evidence("ev-a1", "run-a1"),
    ]
    link, = build_shared_links(network, requests=requests, evidence=evidence)
    transaction, = link.transactions
    assert transaction.transfer.transaction_id == "tx-context"
    assert transaction.transfer.timestamp == TRANSFER_TIME
    assert [(row.evidence_id, row.run_id) for row in transaction.source_evidence] == [
        ("ev-a1", "run-a1"), ("ev-a2", "run-a2"),
    ]
    assert transaction.target_evidence[0].observed_at == EVIDENCE_TIME
    assert transaction.target_evidence[0].evidence_id == "ev-b"
    assert build_shared_links(network, requests=reversed(requests), evidence=reversed(evidence)) == (link,)
    assert build_shared_links(network, requests=requests, evidence=evidence[::2])[0].transactions == ()


def test_future_evidence_does_not_change_snapshot_links(network):
    requests = [_request("run-a", "alpha"), _request("run-b", "beta")]
    evidence = [_evidence("ev-a", "run-a")]
    expected = build_shared_links(network, requests=requests, evidence=evidence)
    later = _evidence("ev-b", "run-b", at="2026-01-01T10:05:00.0000001Z")
    assert build_shared_links(network, requests=requests, evidence=[*evidence, later]) == expected
    assert build_shared_links(
        network, requests=requests, evidence=[*evidence, later | {"observed_at": SNAPSHOT}],
    )[0].transactions


@pytest.mark.parametrize("defect,message", [
    ("wrong_snapshot", "does not belong"),
    ("unknown_run", "unknown AFCE run"),
    ("unknown_payment", "outside the selected graph"),
    ("early_observation", "predates transaction"),
    ("duplicate_evidence", "duplicate evidence ID"),
])
def test_rejects_in_scope_evidence_with_invalid_provenance(network, defect, message):
    requests = [_request("run-a", "alpha")]
    evidence = [_evidence("ev-a", "run-a")]
    if defect == "wrong_snapshot":
        requests[0]["snapshot_id"] = "other"
    elif defect == "unknown_run":
        evidence[0]["run_id"] = "other"
    elif defect == "unknown_payment":
        evidence[0]["transaction_ids"] = ["outside"]
    elif defect == "early_observation":
        evidence[0]["observed_at"] = "2026-01-01T10:00:59Z"
    else:
        evidence.append(evidence[0])
    with pytest.raises(ValueError, match=message):
        build_shared_links(network, requests=requests, evidence=evidence)
