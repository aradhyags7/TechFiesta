from dataclasses import replace

import pytest

from stratum_intelligence.genome.normalization import FingerprintVector
from stratum_intelligence.nexus.network_links import build_observed_links
from stratum_intelligence.nexus.operation_graph import RingRef, build_operation_graph
from stratum_intelligence.nexus.shared_entities import build_shared_links
from stratum_intelligence.nexus.similarity_leads import build_similarity_leads


CUTOFF = "2026-01-10T10:00:00Z"
EARLIER = "2026-01-05T10:00:00Z"
LATER = "2026-01-10T10:00:00.0000001Z"
ALPHA = RingRef("current", "alpha")
BETA = RingRef("current", "beta")
GAMMA = RingRef("current", "gamma")
HISTORICAL_BETA = RingRef("past", "beta")


@pytest.fixture
def network():
    transactions = [
        {
            "schema_version": "1.0.0", "transaction_id": name, "dataset_id": "synthetic-graph",
            "source_account_id": source, "destination_account_id": target,
            "timestamp": "2026-01-10T09:00:00Z", "amount_minor": 100, "currency": "INR",
        }
        for name, source, target in [("tx-ab", "A", "B"), ("tx-bc", "B", "C"), ("tx-xc", "X", "C")]
    ]
    return build_observed_links(
        snapshot={
            "schema_version": "1.0.0", "snapshot_id": "current", "graph_id": "source-graph",
            "as_of": CUTOFF,
        },
        graph={
            "schema_version": "1.0.0", "graph_id": "source-graph", "as_of": CUTOFF,
            "account_ids": ["A", "B", "C", "D", "X"],
            "transaction_ids": [row["transaction_id"] for row in transactions],
        },
        candidate_rings=[
            {"schema_version": "1.0.0", "snapshot_id": "current", "ring_id": ring_id,
             "account_ids": accounts, "score": 0.7}
            for ring_id, accounts in [
                ("alpha", ["A", "X"]), ("beta", ["B", "X"]), ("gamma", ["C"]), ("isolated", ["D"]),
            ]
        ],
        transactions=transactions,
    )


def _leads(*, source_ready=CUTOFF):
    query = FingerprintVector(
        "alpha", "current", CUTOFF, "INR", "query-run",
        "layout", "profile", ("density", "burstiness"), (1.0, 1.0),
    )
    first = replace(query, ring_id="beta", snapshot_id="past", as_of=EARLIER, run_id="run-1")
    second = replace(first, run_id="run-2", values=(1.0, 0.0))
    return build_similarity_leads(
        query, [first, second], available_at={
            ("alpha", "current", "query-run"): source_ready,
            ("beta", "past", "run-1"): EARLIER,
            ("beta", "past", "run-2"): EARLIER,
        },
    )


def test_graph_preserves_parallel_evidence_directions_and_snapshot_qualified_nodes(network):
    shared, = build_shared_links(network)
    leads = _leads()
    graph = build_operation_graph(network, shared_links=[shared], similarity_leads=leads)
    assert graph.observed is network
    assert graph.observed.ambiguous_transfers[0].transfer.transaction_id == "tx-xc"
    by_ref = {node.ref: node for node in graph.nodes}
    assert len(by_ref) == 5
    assert by_ref[BETA].membership.account_ids == ("B", "X")
    assert by_ref[BETA].membership.candidate_score == 0.7
    assert by_ref[HISTORICAL_BETA].membership is None
    assert by_ref[HISTORICAL_BETA].historical
    assert by_ref[HISTORICAL_BETA].as_of == EARLIER

    parallel = [edge for edge in graph.edges if edge.source == ALPHA and edge.target == BETA]
    assert [edge.kind for edge in parallel] == ["observed_transfer", "shared_evidence"]
    assert [edge.directed for edge in parallel] == [True, False]
    assert parallel[0].evidence is network.links[0]
    assert parallel[0].evidence.value_by_currency_minor == {"INR": 100}
    assert parallel[1].evidence is shared
    assert parallel[1].evidence.shared_account_ids == ("X",)

    inferred = [edge for edge in graph.edges if edge.target == HISTORICAL_BETA]
    assert [edge.kind for edge in inferred] == ["similarity", "similarity"]
    assert [edge.evidence for edge in inferred] == list(leads)
    assert len(graph.edges) == 5


def test_neighbors_keep_evidence_layers_and_directions_independent(network):
    graph = build_operation_graph(
        network, shared_links=build_shared_links(network), similarity_leads=_leads(),
    )
    assert graph.neighbors(BETA, kind="observed_transfer", direction="incoming") == (ALPHA,)
    assert graph.neighbors(BETA, kind="observed_transfer", direction="outgoing") == (GAMMA,)
    assert graph.neighbors(BETA, kind="shared_evidence", direction="outgoing") == (ALPHA,)
    assert graph.neighbors(BETA, kind="shared_evidence", direction="incoming") == (ALPHA,)
    assert graph.neighbors(ALPHA, kind="similarity", direction="outgoing") == (HISTORICAL_BETA,)
    assert graph.neighbors(HISTORICAL_BETA, kind="observed_transfer") == ()
    assert graph.neighbors(RingRef("current", "isolated"), kind="observed_transfer") == ()
    with pytest.raises(ValueError, match="unknown Nexus graph node"):
        graph.neighbors(RingRef("unknown", "beta"), kind="observed_transfer")


def test_readiness_filters_historical_leads_until_review_cutoff(network):
    leads = _leads(source_ready=LATER)
    before = build_operation_graph(network, similarity_leads=leads)
    assert before == build_operation_graph(network)
    ready = build_operation_graph(network, similarity_leads=leads, review_at=LATER)
    assert ready.review_at == LATER
    assert ready.neighbors(ALPHA, kind="similarity") == (HISTORICAL_BETA,)
    with pytest.raises(ValueError, match="review cannot precede"):
        build_operation_graph(network, review_at="2026-01-09T10:00:00Z")


def test_reordering_and_duplicate_evidence_leave_graph_unchanged(network):
    shared = build_shared_links(network)
    leads = _leads()
    expected = build_operation_graph(network, shared_links=shared, similarity_leads=leads)
    reordered = replace(network, rings=network.rings[::-1], links=network.links[::-1])
    result = build_operation_graph(
        reordered, shared_links=shared * 2, similarity_leads=(*reversed(leads), leads[0]),
    )
    assert result.nodes == expected.nodes
    assert result.edges == expected.edges
    with pytest.raises(ValueError, match="conflicting Nexus links"):
        build_operation_graph(network, similarity_leads=[leads[0], replace(leads[0], score=0.9)])


@pytest.mark.parametrize("defect,message", [
    ("shared_snapshot", "shared link belongs"),
    ("shared_graph", "shared link belongs"),
    ("self_transfer", "distinct current rings"),
    ("query_snapshot", "source must be a ring"),
    ("late_target", "unavailable at the query cutoff"),
    ("same_ring", "connect different rings"),
    ("snapshot_conflict", "conflicting cutoffs"),
])
def test_rejects_links_with_incompatible_provenance(network, defect, message):
    shared = list(build_shared_links(network))
    leads = list(_leads())
    if defect == "shared_snapshot":
        shared[0] = replace(shared[0], snapshot_id="other")
    elif defect == "shared_graph":
        shared[0] = replace(shared[0], graph_id="other")
    elif defect == "self_transfer":
        network = replace(network, links=(replace(network.links[0], target_ring_id="alpha"),))
    elif defect == "query_snapshot":
        leads[0] = replace(leads[0], source=replace(leads[0].source, snapshot_id="other"))
    elif defect == "late_target":
        leads[0] = replace(leads[0], target=replace(leads[0].target, available_at=LATER))
    elif defect == "same_ring":
        leads[0] = replace(leads[0], target=replace(leads[0].target, ring_id="alpha"))
    else:
        different = "2026-01-06T10:00:00Z"
        leads[1] = replace(
            leads[1], target=replace(leads[1].target, as_of=different, available_at=different),
        )
    with pytest.raises(ValueError, match=message):
        build_operation_graph(network, shared_links=shared, similarity_leads=leads)
