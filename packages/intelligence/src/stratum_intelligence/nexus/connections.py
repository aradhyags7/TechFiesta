"""Locate structural bridges and common payment endpoints for Nexus review."""

from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

from ..spectra.inputs import ObservedTransfer
from .network_links import ObservedNetwork, _rings_by_account
from .operation_graph import NexusGraph, RingEdge, RingRef
from .shared_entities import SharedIdentifier, SharedNetworkLink


@dataclass(frozen=True)
class BridgeRing:
    ring: RingRef
    groups_after_removal: int
    supporting_edges: tuple[RingEdge, ...]


@dataclass(frozen=True)
class EndpointContact:
    ring: RingRef
    direction: Literal["incoming", "outgoing"]
    transfer: ObservedTransfer


@dataclass(frozen=True)
class CommonAccountEndpoint:
    account_id: str
    contacts: tuple[EndpointContact, ...]

    @property
    def ring_refs(self) -> tuple[RingRef, ...]:
        return tuple(sorted({contact.ring for contact in self.contacts}))


@dataclass(frozen=True)
class PaymentEndpointEvidence:
    source: RingRef
    target: RingRef
    identifier: SharedIdentifier


@dataclass(frozen=True)
class VerifiedPaymentEndpoint:
    namespace: str
    identifier_id: str
    evidence: tuple[PaymentEndpointEvidence, ...]

    @property
    def ring_refs(self) -> tuple[RingRef, ...]:
        return tuple(sorted({ring for item in self.evidence for ring in (item.source, item.target)}))


@dataclass(frozen=True)
class NexusConnections:
    snapshot_id: str
    graph_id: str
    as_of: str
    review_at: str
    bridge_rings: tuple[BridgeRing, ...]
    common_account_endpoints: tuple[CommonAccountEndpoint, ...]
    verified_payment_endpoints: tuple[VerifiedPaymentEndpoint, ...]


def _bridge_rings(edges: tuple[RingEdge, ...]) -> tuple[BridgeRing, ...]:
    neighbors: dict[RingRef, set[RingRef]] = defaultdict(set)
    incident: dict[RingRef, list[RingEdge]] = defaultdict(list)
    for edge in edges:
        neighbors[edge.source].add(edge.target)
        neighbors[edge.target].add(edge.source)
        incident[edge.source].append(edge)
        incident[edge.target].append(edge)

    discovered: dict[RingRef, int] = {}
    earliest: dict[RingRef, int] = {}
    bridges = []
    for root in neighbors:
        if root in discovered:
            continue
        discovered[root] = earliest[root] = len(discovered)
        pending = [(root, iter(neighbors[root]))]
        detached_branches: dict[RingRef, int] = defaultdict(int)
        while pending:
            ring, adjacent = pending[-1]
            neighbor = next(adjacent, None)
            if neighbor is None:
                pending.pop()
                if pending:
                    parent = pending[-1][0]
                    earliest[parent] = min(earliest[parent], earliest[ring])
                    # This branch cannot reach an ancestor without passing through its parent.
                    if earliest[ring] >= discovered[parent]:
                        detached_branches[parent] += 1
            elif len(pending) == 1 or neighbor != pending[-2][0]:
                if neighbor in discovered:
                    earliest[ring] = min(earliest[ring], discovered[neighbor])
                else:
                    discovered[neighbor] = earliest[neighbor] = len(discovered)
                    pending.append((neighbor, iter(neighbors[neighbor])))

        for ring, branches in detached_branches.items():
            # For a non-root ring, the part containing its parent also remains.
            groups = branches if ring == root else branches + 1
            if groups > 1:
                bridges.append(BridgeRing(ring, groups, tuple(incident[ring])))
    return tuple(sorted(bridges, key=lambda bridge: bridge.ring))


def _common_account_endpoints(network: ObservedNetwork) -> tuple[CommonAccountEndpoint, ...]:
    memberships = _rings_by_account(network.rings)
    contacts: dict[str, list[EndpointContact]] = defaultdict(list)
    for transfer in network.observed_transfers:
        source, target = transfer.source_account_id, transfer.destination_account_id
        source_rings, target_rings = memberships.get(source, []), memberships.get(target, [])
        if len(source_rings) > 1 or len(target_rings) > 1 or source_rings == target_rings:
            continue
        if source_rings:
            ring = RingRef(network.snapshot_id, source_rings[0])
            contacts[target].append(EndpointContact(ring, "incoming", transfer))
        if target_rings:
            ring = RingRef(network.snapshot_id, target_rings[0])
            contacts[source].append(EndpointContact(ring, "outgoing", transfer))

    return tuple(
        CommonAccountEndpoint(account, tuple(rows))
        for account, rows in sorted(contacts.items())
        if len({row.ring for row in rows}) >= 2
    )


def _verified_payment_endpoints(edges: tuple[RingEdge, ...]) -> tuple[VerifiedPaymentEndpoint, ...]:
    endpoints: dict[tuple[str, str], list[PaymentEndpointEvidence]] = defaultdict(list)
    for edge in edges:
        link = edge.evidence
        if isinstance(link, SharedNetworkLink):
            for identifier in link.identifiers:
                if identifier.kind == "payment_endpoint":
                    endpoints[identifier.namespace, identifier.identifier_id].append(
                        PaymentEndpointEvidence(edge.source, edge.target, identifier)
                    )
    return tuple(
        VerifiedPaymentEndpoint(namespace, identifier_id, tuple(evidence))
        for (namespace, identifier_id), evidence in sorted(endpoints.items())
    )


def analyze_nexus_connections(graph: NexusGraph) -> NexusConnections:
    """Summarize bridge rings and common endpoints with their source evidence."""
    network = graph.observed
    supported = graph.supporting_edges()
    return NexusConnections(
        snapshot_id=network.snapshot_id,
        graph_id=network.graph_id,
        as_of=network.as_of,
        review_at=graph.review_at,
        bridge_rings=_bridge_rings(supported),
        common_account_endpoints=_common_account_endpoints(network),
        verified_payment_endpoints=_verified_payment_endpoints(supported),
    )
