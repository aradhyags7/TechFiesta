from stratum_intelligence.genome.normalization import FingerprintVector
from stratum_intelligence.nexus.connections import analyze_nexus_connections
from stratum_intelligence.nexus.network_links import build_observed_links
from stratum_intelligence.nexus.operation_graph import RingRef, build_operation_graph
from stratum_intelligence.nexus.shared_entities import IdentifierAssociation, build_shared_links
from stratum_intelligence.nexus.similarity_leads import build_similarity_leads


CUTOFF = "2026-01-10T10:00:00Z"
PAYMENT_TIME = "2026-01-10T09:00:00Z"
REVIEW = "2026-01-10T11:00:00Z"


def _network(rings, payments, *, unselected=()):
    rows = [*payments, *unselected]
    account_ids = {account for accounts in rings.values() for account in accounts}
    account_ids.update(account for _, source, target in rows for account in (source, target))
    return build_observed_links(
        snapshot={
            "schema_version": "1.0.0", "snapshot_id": "current", "graph_id": "graph",
            "as_of": CUTOFF,
        },
        graph={
            "schema_version": "1.0.0", "graph_id": "graph", "as_of": CUTOFF,
            "account_ids": sorted(account_ids),
            "transaction_ids": [payment_id for payment_id, _, _ in payments],
        },
        candidate_rings=[
            {
                "schema_version": "1.0.0", "snapshot_id": "current", "ring_id": ring_id,
                "account_ids": accounts, "score": 0.7,
            }
            for ring_id, accounts in rings.items()
        ],
        transactions=[
            {
                "schema_version": "1.0.0", "transaction_id": payment_id, "dataset_id": "synthetic",
                "source_account_id": source, "destination_account_id": target,
                "timestamp": REVIEW if (payment_id, source, target) in unselected else PAYMENT_TIME,
                "amount_minor": 100, "currency": "INR",
            }
            for payment_id, source, target in rows
        ],
    )


def test_bridge_ring_connects_planted_groups_and_preserves_parallel_support():
    rings = {name.lower(): [name] for name in "ABCDEFGHI"}
    rings["c"].append("X")
    rings["d"].append("X")
    payments = [
        (f"tx-{source}{target}", source, target)
        for source, target in [
            ("A", "B"), ("B", "C"), ("C", "A"), ("D", "E"), ("E", "F"), ("F", "D"),
            ("C", "D"), ("D", "C"), ("G", "H"),
        ]
    ]
    network = _network(rings, payments)
    graph = build_operation_graph(network, shared_links=build_shared_links(network), review_at=REVIEW)

    report = analyze_nexus_connections(graph)
    assert (report.snapshot_id, report.graph_id, report.as_of, report.review_at) == (
        "current", "graph", CUTOFF, REVIEW,
    )
    assert [(item.ring.ring_id, item.groups_after_removal) for item in report.bridge_rings] == [
        ("c", 2), ("d", 2),
    ]
    for bridge in report.bridge_rings:
        assert bridge.supporting_edges == tuple(
            edge for edge in graph.edges if bridge.ring in (edge.source, edge.target)
        )

    replay = _network(dict(reversed(tuple(rings.items()))), list(reversed(payments)))
    assert analyze_nexus_connections(build_operation_graph(
        replay, shared_links=build_shared_links(replay), review_at=REVIEW,
    )) == report


def test_bridge_root_counts_branches_and_similarity_leads_stay_outside_analysis():
    network = _network(
        {"a": ["A", "X", "Y", "Z"], "b": ["B", "X"], "c": ["C", "Y"], "d": ["D", "Z"]},
        [],
    )
    old_cutoff = "2026-01-05T10:00:00Z"
    earlier = FingerprintVector(
        "related", "past", old_cutoff, "INR", "old", "layout", "profile", ("density",), (1.0,),
    )
    leads = []
    for ring in ("b", "c"):
        query = FingerprintVector(
            ring, "current", CUTOFF, "INR", "query", "layout", "profile", ("density",), (1.0,),
        )
        leads.extend(build_similarity_leads(
            query, [earlier], minimum_shared=1,
            available_at={(ring, "current", "query"): CUTOFF, ("related", "past", "old"): old_cutoff},
        ))
    shared = build_shared_links(network)
    graph = build_operation_graph(network, shared_links=shared, similarity_leads=leads)
    assert len(leads) == 2
    report = analyze_nexus_connections(graph)
    bridge, = report.bridge_rings
    assert (bridge.ring, bridge.groups_after_removal) == (RingRef("current", "a"), 3)
    assert [edge.evidence for edge in bridge.supporting_edges] == list(shared)
    assert report == analyze_nexus_connections(build_operation_graph(network, shared_links=shared))
    assert analyze_nexus_connections(build_operation_graph(network, similarity_leads=leads)).bridge_rings == ()


def test_common_accounts_require_distinct_ring_contacts_and_keep_payment_direction():
    network = _network(
        {"a": ["A", "U"], "b": ["B", "U"], "c": ["C", "C2"]},
        [
            ("tx-A-C", "A", "C"), ("tx-B-C", "B", "C"), ("tx-C2-C", "C2", "C"),
            ("tx-A-S", "A", "S"), ("tx-B-S", "B", "S"), ("tx-A-S2", "A", "S"),
            ("tx-F-A", "F", "A"), ("tx-F-B", "F", "B"),
            ("tx-A-R", "A", "R"), ("tx-R-B", "R", "B"),
            ("tx-A-W", "A", "W"), ("tx-U-W", "U", "W"), ("tx-W-R", "W", "R"),
        ],
        unselected=[("tx-B-W", "B", "W")],
    )
    report = analyze_nexus_connections(build_operation_graph(network, review_at=REVIEW))
    by_account = {item.account_id: item for item in report.common_account_endpoints}
    assert list(by_account) == ["C", "F", "R", "S"]
    assert all(item.ring_refs == (RingRef("current", "a"), RingRef("current", "b"))
               for item in by_account.values())
    assert [contact.direction for contact in by_account["F"].contacts] == ["outgoing", "outgoing"]
    assert [contact.direction for contact in by_account["R"].contacts] == ["incoming", "outgoing"]
    assert [contact.transfer.transaction_id for contact in by_account["C"].contacts] == ["tx-A-C", "tx-B-C"]
    assert [contact.transfer.transaction_id for contact in by_account["S"].contacts] == [
        "tx-A-S", "tx-A-S2", "tx-B-S",
    ]
    first = by_account["S"].contacts[0]
    original = next(row for row in network.observed_transfers if row.transaction_id == "tx-A-S")
    assert first.transfer is original
    assert first.direction == "incoming"


def test_verified_endpoint_evidence_preserves_namespaces_and_associations():
    network = _network({ring: [ring.upper()] for ring in "abcd"}, [])
    associations = [
        IdentifierAssociation(account, kind, namespace, "opaque", evidence_id, PAYMENT_TIME, verified)
        for account, kind, namespace, evidence_id, verified in [
            ("A", "payment_endpoint", "first", "ev-a", CUTOFF),
            ("B", "payment_endpoint", "first", "ev-b", CUTOFF),
            ("C", "payment_endpoint", "first", "ev-c-late", REVIEW),
            ("C", "payment_endpoint", "second", "ev-c", CUTOFF),
            ("D", "payment_endpoint", "second", "ev-d", CUTOFF),
            ("A", "device", "second", "ev-device-a", CUTOFF),
            ("C", "device", "second", "ev-device-c", CUTOFF),
        ]
    ]
    shared = build_shared_links(network, identifier_associations=associations)
    report = analyze_nexus_connections(build_operation_graph(network, shared_links=shared, review_at=REVIEW))
    first, second = report.verified_payment_endpoints
    assert [(endpoint.namespace, endpoint.identifier_id) for endpoint in (first, second)] == [
        ("first", "opaque"), ("second", "opaque"),
    ]
    assert first.ring_refs == (RingRef("current", "a"), RingRef("current", "b"))
    assert second.ring_refs == (RingRef("current", "c"), RingRef("current", "d"))
    evidence, = first.evidence
    assert evidence.identifier.source_associations == (associations[0],)
    assert evidence.identifier.target_associations == (associations[1],)
    assert report.common_account_endpoints == ()
