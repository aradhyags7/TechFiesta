from dataclasses import replace
from itertools import combinations

import pytest

from stratum_intelligence.genome.normalization import FingerprintVector
from stratum_intelligence.nexus.network_links import build_observed_links
from stratum_intelligence.nexus.operation_graph import RingRef, build_operation_graph
from stratum_intelligence.nexus.operations import find_candidate_operations
from stratum_intelligence.nexus.shared_entities import IdentifierAssociation, build_shared_links
from stratum_intelligence.nexus.similarity_leads import build_similarity_leads


CUTOFF = "2026-01-10T10:00:00Z"
PAYMENT_TIME = "2026-01-10T09:00:00Z"
HISTORICAL_CUTOFF = "2026-01-05T10:00:00Z"


def _network(rings, payments, *, snapshot_id="current"):
    return build_observed_links(
        snapshot={
            "schema_version": "1.0.0", "snapshot_id": snapshot_id, "graph_id": "graph",
            "as_of": CUTOFF,
        },
        graph={
            "schema_version": "1.0.0", "graph_id": "graph", "as_of": CUTOFF,
            "account_ids": sorted({account for accounts in rings.values() for account in accounts}),
            "transaction_ids": [payment_id for payment_id, _, _ in payments],
        },
        candidate_rings=[
            {
                "schema_version": "1.0.0", "snapshot_id": snapshot_id, "ring_id": ring_id,
                "account_ids": accounts, "score": 0.7,
            }
            for ring_id, accounts in rings.items()
        ],
        transactions=[
            {
                "schema_version": "1.0.0", "transaction_id": payment_id, "dataset_id": "synthetic",
                "source_account_id": source, "destination_account_id": target,
                "timestamp": PAYMENT_TIME, "amount_minor": 100, "currency": "INR",
            }
            for payment_id, source, target in payments
        ],
    )


def _similarity_leads(*ring_ids):
    earlier = FingerprintVector(
        "b", "past", HISTORICAL_CUTOFF, "INR", "past-run",
        "layout", "profile", ("density", "burstiness"), (1.0, 1.0),
    )
    leads = []
    for ring_id in ring_ids:
        query = replace(earlier, ring_id=ring_id, snapshot_id="current", as_of=CUTOFF, run_id="query")
        leads.extend(build_similarity_leads(
            query, [earlier], available_at={
                (ring_id, "current", "query"): CUTOFF,
                ("b", "past", "past-run"): HISTORICAL_CUTOFF,
            },
        ))
    return leads


def test_operation_keeps_observed_support_and_shared_provenance():
    network = _network(
        {"a": ["A"], "b": ["B", "X"], "c": ["C", "X"], "d": ["D"]},
        [("tx-ba", "B", "A"), ("tx-xd", "X", "D")],
    )
    requests = [
        {
            "schema_version": "1.0.0", "run_id": f"run-{ring}", "ring_id": ring,
            "snapshot_id": "current", "seed_transaction_ids": ["tx-ba"], "max_states": 100,
        }
        for ring in ("a", "b")
    ]
    evidence = [
        {
            "schema_version": "1.0.0", "evidence_id": f"ev-cited-{ring}", "run_id": f"run-{ring}",
            "observed_at": CUTOFF, "transaction_ids": ["tx-ba"],
        }
        for ring in ("a", "b")
    ]
    associations = [
        IdentifierAssociation(
            account, "device", "synthetic-issuer", "opaque-id", f"ev-device-{account}",
            PAYMENT_TIME, CUTOFF,
        )
        for account in ("A", "B")
    ]
    links = build_shared_links(network, requests=requests, evidence=evidence, identifier_associations=associations)
    graph = build_operation_graph(network, shared_links=links)

    candidate, = find_candidate_operations(graph)
    assert (candidate.snapshot_id, candidate.as_of, candidate.review_at) == ("current", CUTOFF, CUTOFF)
    assert candidate.ring_ids == ("a", "b", "c")
    assert candidate.members == graph.nodes[:3]
    assert candidate.members[1].membership.candidate_score == 0.7
    assert candidate.supporting_edges == graph.edges
    assert [(edge.source.ring_id, edge.target.ring_id, edge.directed) for edge in candidate.supporting_edges] == [
        ("a", "b", False), ("b", "a", True), ("b", "c", False),
    ]
    assert candidate.transaction_ids == ("tx-ba",)
    assert candidate.evidence_ids == ("ev-cited-a", "ev-cited-b", "ev-device-A", "ev-device-B")
    assert candidate.similarity_context == ()
    assert network.ambiguous_transfers[0].transfer.transaction_id == "tx-xd"

    shared_only, = find_candidate_operations(build_operation_graph(replace(network, links=()), shared_links=links))
    assert shared_only.operation_id == candidate.operation_id
    assert shared_only.transaction_ids == ("tx-ba",)


def test_similarity_context_cannot_connect_current_groups_or_add_members():
    network = _network(
        {ring: [ring.upper()] for ring in "abdef"}, [("tx-ab", "A", "B"), ("tx-de", "D", "E")],
    )
    leads = _similarity_leads("a", "d", "f")
    graph = build_operation_graph(network, similarity_leads=leads)
    candidates = find_candidate_operations(graph)
    assert [item.ring_ids for item in candidates] == [("a", "b"), ("d", "e")]
    assert [item.similarity_context[0].target for item in candidates] == [RingRef("past", "b")] * 2
    assert [item.similarity_context[0].evidence for item in candidates] == leads[:2]
    assert [item.operation_id for item in candidates] == [
        item.operation_id for item in find_candidate_operations(build_operation_graph(network))
    ]
    assert find_candidate_operations(build_operation_graph(replace(network, links=()), similarity_leads=leads)) == ()


def test_candidate_identity_is_stable_in_one_snapshot_and_scoped_between_snapshots():
    rings = {ring: [ring.upper()] for ring in "abc"}
    payments = [("tx-ab", "A", "B"), ("tx-cb", "C", "B")]
    network = _network(rings, payments)
    leads = _similarity_leads("c", "a")
    expected, = find_candidate_operations(build_operation_graph(network, similarity_leads=leads))
    reordered = replace(network, links=network.links[::-1], rings=network.rings[::-1])
    assert find_candidate_operations(build_operation_graph(reordered, similarity_leads=reversed(leads))) == (expected,)
    later, = find_candidate_operations(build_operation_graph(_network(rings, payments, snapshot_id="another")))
    assert later.ring_ids == expected.ring_ids
    assert later.operation_id != expected.operation_id
    assert expected.evidence_ids == ()


def test_empty_links_and_ambiguous_transfers_do_not_create_an_operation():
    network = _network(
        {"a": ["A", "X"], "b": ["B", "X"], "c": ["C"]},
        [("tx-ab", "A", "B"), ("tx-xc", "X", "C")],
    )
    empty_network = replace(network, links=(replace(network.links[0], transfers=()),))
    empty_shared = replace(build_shared_links(network)[0], shared_account_ids=())
    assert len(empty_network.ambiguous_transfers) == 1
    assert find_candidate_operations(build_operation_graph(empty_network, shared_links=[empty_shared])) == ()


@pytest.mark.parametrize("bridge,predicted_count", [(False, 6), (True, 15)])
def test_planted_operation_pairwise_overlap(bridge, predicted_count):
    planted = ("abc", "def")
    rings = {ring: [ring.upper()] for group in planted for ring in group}
    payments = [
        (f"tx-{source}{target}", source, target)
        for group in planted for source, target in combinations(group.upper(), 2)
    ]
    if bridge:
        payments.append(("tx-CD", "C", "D"))
    candidates = find_candidate_operations(build_operation_graph(_network(rings, payments)))
    expected = {pair for group in planted for pair in combinations(group, 2)}
    predicted = {pair for candidate in candidates for pair in combinations(candidate.ring_ids, 2)}
    assert len(predicted) == predicted_count
    assert len(predicted & expected) == len(expected) == 6
