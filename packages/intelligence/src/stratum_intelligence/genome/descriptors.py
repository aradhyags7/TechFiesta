"""Describe the observed structure of a candidate ring."""

from collections import Counter
from dataclasses import dataclass

from ..graph_structure import directed_layer_count
from ..spectra.inputs import SpectraInputs


@dataclass(frozen=True)
class StructuralDescriptors:
    account_count: int
    directed_edge_count: int
    in_degree_histogram: tuple[int, ...]
    out_degree_histogram: tuple[int, ...]
    source_count: int
    sink_count: int
    isolated_count: int
    branching_in_count: int
    branching_out_count: int
    layer_count: int

    @property
    def density(self) -> float | None:
        if self.account_count < 2:
            return None
        return self.directed_edge_count / (self.account_count * (self.account_count - 1))


def _degree_histogram(degrees: tuple[int, ...]) -> tuple[int, ...]:
    histogram = Counter(degrees)
    return tuple(histogram[degree] for degree in range(max(degrees, default=-1) + 1))


def _observed_ring_edges(inputs: SpectraInputs) -> set[tuple[str, str]]:
    members = set(inputs.ring_account_ids)
    return {
        (transfer.source_account_id, transfer.destination_account_id)
        for transfer in inputs.observed_transfers
        if transfer.source_account_id in members
        and transfer.destination_account_id in members
        and transfer.source_account_id != transfer.destination_account_id
    }


def compute_structural_descriptors(inputs: SpectraInputs) -> StructuralDescriptors:
    """Summarize distinct directed edges between members at the selected snapshot."""
    edges = _observed_ring_edges(inputs)
    incoming = Counter(target for _, target in edges)
    outgoing = Counter(source for source, _ in edges)
    degrees = tuple((incoming[account], outgoing[account]) for account in inputs.ring_account_ids)
    return StructuralDescriptors(
        account_count=len(inputs.ring_account_ids),
        directed_edge_count=len(edges),
        in_degree_histogram=_degree_histogram(tuple(in_degree for in_degree, _ in degrees)),
        out_degree_histogram=_degree_histogram(tuple(out_degree for _, out_degree in degrees)),
        source_count=sum(in_degree == 0 and out_degree > 0 for in_degree, out_degree in degrees),
        sink_count=sum(in_degree > 0 and out_degree == 0 for in_degree, out_degree in degrees),
        isolated_count=sum(in_degree == out_degree == 0 for in_degree, out_degree in degrees),
        branching_in_count=sum(in_degree >= 2 for in_degree, _ in degrees),
        branching_out_count=sum(out_degree >= 2 for _, out_degree in degrees),
        layer_count=directed_layer_count(inputs.ring_account_ids, edges),
    )
