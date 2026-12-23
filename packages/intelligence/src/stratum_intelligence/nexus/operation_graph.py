"""Assemble Nexus rings and their evidence into a snapshot-scoped graph."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from ..genome.normalization import _utc_key
from .network_links import ObservedNetwork, ObservedNetworkLink, RingMembership
from .shared_entities import SharedNetworkLink
from .similarity_leads import SimilarityLead


LinkKind = Literal["observed_transfer", "shared_evidence", "similarity"]
Direction = Literal["incoming", "outgoing", "either"]
LinkEvidence = ObservedNetworkLink | SharedNetworkLink | SimilarityLead


@dataclass(frozen=True, order=True)
class RingRef:
    snapshot_id: str
    ring_id: str


EdgeKey = tuple[RingRef, RingRef, LinkKind, tuple[str, ...]]


@dataclass(frozen=True)
class RingNode:
    ref: RingRef
    as_of: str
    membership: RingMembership | None

    @property
    def historical(self) -> bool:
        return self.membership is None


@dataclass(frozen=True)
class RingEdge:
    source: RingRef
    target: RingRef
    evidence: LinkEvidence

    @property
    def kind(self) -> LinkKind:
        if isinstance(self.evidence, SharedNetworkLink):
            return "shared_evidence"
        return self.evidence.kind

    @property
    def directed(self) -> bool:
        return self.kind != "shared_evidence"


@dataclass(frozen=True)
class NexusGraph:
    observed: ObservedNetwork
    review_at: str
    nodes: tuple[RingNode, ...]
    edges: tuple[RingEdge, ...]

    def supporting_edges(self) -> tuple[RingEdge, ...]:
        """Return nonempty observed or shared links between distinct current rings."""
        current = {
            node.ref for node in self.nodes
            if node.ref.snapshot_id == self.observed.snapshot_id and not node.historical
        }
        supported = []
        for edge in self.edges:
            if edge.source not in current or edge.target not in current or edge.source == edge.target:
                continue
            evidence = edge.evidence
            if isinstance(evidence, ObservedNetworkLink) and evidence.transfers:
                supported.append(edge)
            elif isinstance(evidence, SharedNetworkLink) and (
                evidence.shared_account_ids or evidence.identifiers or evidence.transactions
            ):
                supported.append(edge)
        return tuple(supported)

    def neighbors(
        self, ref: RingRef, *, kind: LinkKind, direction: Direction = "either"
    ) -> tuple[RingRef, ...]:
        """Return distinct neighboring rings for the chosen evidence type."""
        if direction not in ("incoming", "outgoing", "either"):
            raise ValueError("direction must be incoming, outgoing or either")
        if kind not in ("observed_transfer", "shared_evidence", "similarity"):
            raise ValueError("unknown Nexus graph link kind")
        if not any(node.ref == ref for node in self.nodes):
            raise ValueError(f"unknown Nexus graph node: {ref}")
        found = set()
        for edge in self.edges:
            if edge.kind != kind:
                continue
            if edge.source == ref and (not edge.directed or direction != "incoming"):
                found.add(edge.target)
            if edge.target == ref and (not edge.directed or direction != "outgoing"):
                found.add(edge.source)
        return tuple(sorted(found))


def _add_edge(edges: dict[EdgeKey, RingEdge], edge: RingEdge, *scope: str) -> None:
    key = (edge.source, edge.target, edge.kind, scope)
    previous = edges.setdefault(key, edge)
    if previous != edge:
        raise ValueError(f"conflicting Nexus links for {edge.source} and {edge.target}")


def build_operation_graph(
    network: ObservedNetwork, *,
    shared_links: Iterable[SharedNetworkLink] = (),
    similarity_leads: Iterable[SimilarityLead] = (),
    review_at: str | None = None,
) -> NexusGraph:
    """Keep each edge's evidence and add references for eligible historical matches."""
    cutoff = _utc_key(network.as_of)
    review_at = network.as_of if review_at is None else review_at
    review_cutoff = _utc_key(review_at)
    if review_cutoff < cutoff:
        raise ValueError("Nexus graph review cannot precede the selected snapshot")

    nodes = {}
    current_refs = {}
    for ring in network.rings:
        if ring.ring_id in current_refs:
            raise ValueError(f"duplicate Nexus graph ring: {ring.ring_id}")
        ref = RingRef(network.snapshot_id, ring.ring_id)
        current_refs[ring.ring_id] = ref
        nodes[ref] = RingNode(ref, network.as_of, ring)

    edges: dict[EdgeKey, RingEdge] = {}
    for link in (*network.links, *shared_links):
        source = current_refs.get(link.source_ring_id)
        target = current_refs.get(link.target_ring_id)
        if source is None or target is None or source == target:
            raise ValueError("observed and shared links must connect distinct current rings")
        if isinstance(link, SharedNetworkLink):
            if (
                link.snapshot_id != network.snapshot_id or link.graph_id != network.graph_id
                or _utc_key(link.as_of) != cutoff
            ):
                raise ValueError("shared link belongs to a different snapshot or graph")
            if source > target:
                raise ValueError("shared links must use canonical ring order")
        _add_edge(edges, RingEdge(source, target, link))

    snapshot_cutoffs = {network.snapshot_id: cutoff}
    for lead in similarity_leads:
        source = current_refs.get(lead.source_ring_id)
        if (
            source is None or lead.source.snapshot_id != network.snapshot_id
            or _utc_key(lead.source.as_of) != cutoff
        ):
            raise ValueError("similarity source must be a ring in the selected snapshot")
        if lead.target_ring_id == lead.source_ring_id:
            raise ValueError("similarity lead must connect different rings")
        source_ready = _utc_key(lead.source.available_at)
        target_cutoff = _utc_key(lead.target.as_of)
        target_ready = _utc_key(lead.target.available_at)
        if source_ready < cutoff or target_cutoff > target_ready:
            raise ValueError("fingerprint availability precedes its snapshot")
        if target_cutoff >= cutoff or target_ready > cutoff:
            raise ValueError("similarity target was unavailable at the query cutoff")
        if source_ready > review_cutoff:
            continue
        previous_cutoff = snapshot_cutoffs.setdefault(lead.target.snapshot_id, target_cutoff)
        if target_cutoff != previous_cutoff:
            raise ValueError("Nexus graph contains conflicting cutoffs for one snapshot")

        target = RingRef(lead.target.snapshot_id, lead.target_ring_id)
        previous_node = nodes.get(target)
        if previous_node is None or lead.target.as_of < previous_node.as_of:
            nodes[target] = RingNode(target, lead.target.as_of, None)
        _add_edge(
            edges, RingEdge(source, target, lead),
            lead.descriptor_version, lead.currency, lead.source.run_id or "", lead.target.run_id or "",
        )

    return NexusGraph(
        network, review_at,
        tuple(nodes[ref] for ref in sorted(nodes)),
        tuple(edges[key] for key in sorted(edges)),
    )
