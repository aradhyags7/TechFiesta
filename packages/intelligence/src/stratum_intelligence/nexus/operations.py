"""Group current rings for review using observed transfers and shared evidence."""

import json
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256

from .network_links import ObservedNetworkLink
from .operation_graph import NexusGraph, RingEdge, RingNode, RingRef
from .shared_entities import SharedNetworkLink


@dataclass(frozen=True)
class OperationCandidate:
    """A proposed grouping with the original supporting links and review context."""

    operation_id: str
    snapshot_id: str
    as_of: str
    review_at: str
    members: tuple[RingNode, ...]
    supporting_edges: tuple[RingEdge, ...]
    similarity_context: tuple[RingEdge, ...]

    @property
    def ring_ids(self) -> tuple[str, ...]:
        return tuple(node.ref.ring_id for node in self.members)

    @property
    def transaction_ids(self) -> tuple[str, ...]:
        transaction_ids = set()
        for edge in self.supporting_edges:
            link = edge.evidence
            if isinstance(link, ObservedNetworkLink):
                transaction_ids.update(link.transaction_ids)
            elif isinstance(link, SharedNetworkLink):
                transaction_ids.update(item.transfer.transaction_id for item in link.transactions)
        return tuple(sorted(transaction_ids))

    @property
    def evidence_ids(self) -> tuple[str, ...]:
        evidence_ids = set()
        for edge in self.supporting_edges:
            link = edge.evidence
            if isinstance(link, SharedNetworkLink):
                for identifier in link.identifiers:
                    evidence_ids.update(
                        item.evidence_id
                        for item in (*identifier.source_associations, *identifier.target_associations)
                    )
                for transaction in link.transactions:
                    evidence_ids.update(
                        item.evidence_id
                        for item in (*transaction.source_evidence, *transaction.target_evidence)
                    )
        return tuple(sorted(evidence_ids))


def find_candidate_operations(graph: NexusGraph) -> tuple[OperationCandidate, ...]:
    """Find connected components of two or more current rings with supporting links."""
    network = graph.observed
    nodes = {
        node.ref: node for node in graph.nodes
        if node.ref.snapshot_id == network.snapshot_id and not node.historical
    }
    neighbors: dict[RingRef, set[RingRef]] = defaultdict(set)
    supported = []
    for edge in graph.edges:
        if edge.source not in nodes or edge.target not in nodes or edge.source == edge.target:
            continue
        link = edge.evidence
        if isinstance(link, ObservedNetworkLink) and link.transfers:
            supported.append(edge)
        elif isinstance(link, SharedNetworkLink) and (
            link.shared_account_ids or link.identifiers or link.transactions
        ):
            supported.append(edge)
        else:
            continue
        neighbors[edge.source].add(edge.target)
        neighbors[edge.target].add(edge.source)

    groups: dict[RingRef, list[RingRef]] = {}
    group_by_ring: dict[RingRef, RingRef] = {}
    for seed in sorted(neighbors):
        if seed in group_by_ring:
            continue
        members = groups[seed] = [seed]
        pending = [seed]
        group_by_ring[seed] = seed
        while pending:
            for neighbor in neighbors[pending.pop()]:
                if neighbor in group_by_ring:
                    continue
                group_by_ring[neighbor] = seed
                members.append(neighbor)
                pending.append(neighbor)

    support_by_group: dict[RingRef, list[RingEdge]] = defaultdict(list)
    for edge in supported:
        support_by_group[group_by_ring[edge.source]].append(edge)

    context_by_group: dict[RingRef, list[RingEdge]] = defaultdict(list)
    for edge in graph.edges:
        if edge.kind == "similarity" and edge.source in group_by_ring:
            context_by_group[group_by_ring[edge.source]].append(edge)

    candidates = []
    for seed, members in groups.items():
        member_refs = sorted(members)
        ring_ids = [ref.ring_id for ref in member_refs]
        identity = json.dumps([network.snapshot_id, ring_ids], separators=(",", ":"))
        candidates.append(OperationCandidate(
            operation_id=f"operation-{sha256(identity.encode('utf-8')).hexdigest()}",
            snapshot_id=network.snapshot_id,
            as_of=network.as_of,
            review_at=graph.review_at,
            members=tuple(nodes[ref] for ref in member_refs),
            supporting_edges=tuple(support_by_group[seed]),
            similarity_context=tuple(context_by_group[seed]),
        ))
    return tuple(candidates)
