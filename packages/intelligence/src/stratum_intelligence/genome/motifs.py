"""Count small directed patterns in the observed ring graph."""

from collections import Counter
from dataclasses import dataclass
from math import comb

from ..spectra.inputs import SpectraInputs
from .descriptors import _observed_ring_edges


@dataclass(frozen=True)
class MotifDescriptors:
    fan_in_count: int
    fan_out_count: int
    two_hop_chain_count: int
    three_hop_chain_count: int
    two_cycle_count: int
    three_cycle_count: int
    four_cycle_count: int
    split_rejoin_count: int


def _four_node_motifs(
    predecessors: dict[str, set[str]], successors: dict[str, set[str]]
) -> tuple[int, int]:
    """Count four-account cycles and pairs of paths with common endpoints."""
    cycle_roots = 0
    split_rejoins = 0
    for source, first_hops in successors.items():
        paths = Counter(
            target
            for middle in first_hops
            for target in successors[middle]
            if target != source
        )
        split_rejoins += sum(comb(count, 2) for count in paths.values())
        for target, count in paths.items():
            return_hops = successors[target] & predecessors[source]
            # A cycle needs two distinct intermediate accounts on the two paths.
            shared_hops = return_hops & first_hops & predecessors[target]
            cycle_roots += count * len(return_hops) - len(shared_hops)

    # Each directed cycle appears once for each possible starting account.
    return cycle_roots // 4, split_rejoins


def compute_motif_descriptors(inputs: SpectraInputs) -> MotifDescriptors:
    """Count motifs over distinct observed edges, allowing additional edges."""
    edges = _observed_ring_edges(inputs)
    predecessors: dict[str, set[str]] = {account: set() for account in inputs.ring_account_ids}
    successors: dict[str, set[str]] = {account: set() for account in inputs.ring_account_ids}
    for source, target in edges:
        predecessors[target].add(source)
        successors[source].add(target)

    reciprocal_edges = 0
    triangle_roots = 0
    three_hop_chains = 0
    for first, second in edges:
        reciprocal = first in successors[second]
        closes_triangle = len(predecessors[first] & successors[second])
        reciprocal_edges += reciprocal
        triangle_roots += closes_triangle
        # Pick endpoints on either side of the middle edge. Exclude a return
        # to either middle account and paths whose endpoints are the same.
        three_hop_chains += (
            (len(predecessors[first]) - reciprocal) * (len(successors[second]) - reciprocal)
            - closes_triangle
        )

    four_cycles, split_rejoins = _four_node_motifs(predecessors, successors)
    two_hop_walks = sum(
        len(predecessors[account]) * len(successors[account]) for account in predecessors
    )
    return MotifDescriptors(
        fan_in_count=sum(comb(len(payers), 2) for payers in predecessors.values()),
        fan_out_count=sum(comb(len(payees), 2) for payees in successors.values()),
        two_hop_chain_count=two_hop_walks - reciprocal_edges,
        three_hop_chain_count=three_hop_chains,
        two_cycle_count=reciprocal_edges // 2,
        three_cycle_count=triangle_roots // 3,
        four_cycle_count=four_cycles,
        split_rejoin_count=split_rejoins,
    )
