"""Resolve observed transfers between candidate rings at a snapshot cutoff."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from math import isfinite
from typing import ClassVar, Literal

from ..spectra.inputs import ObservedTransfer, Record, _observed_transfers, _timestamp_key
from ..spectra.pipeline import _validator


@dataclass(frozen=True)
class RingMembership:
    ring_id: str
    account_ids: tuple[str, ...]
    candidate_score: float


@dataclass(frozen=True)
class ObservedNetworkLink:
    source_ring_id: str
    target_ring_id: str
    transfers: tuple[ObservedTransfer, ...]
    kind: ClassVar[Literal["observed_transfer"]] = "observed_transfer"

    @property
    def transaction_ids(self) -> tuple[str, ...]:
        return tuple(transfer.transaction_id for transfer in self.transfers)

    @property
    def value_by_currency_minor(self) -> dict[str, int]:
        totals: Counter[str] = Counter()
        for transfer in self.transfers:
            totals[transfer.currency] += int(transfer.amount_minor)
        return dict(sorted(totals.items()))


@dataclass(frozen=True)
class AmbiguousTransfer:
    transfer: ObservedTransfer
    source_ring_ids: tuple[str, ...]
    target_ring_ids: tuple[str, ...]


@dataclass(frozen=True)
class ObservedNetwork:
    snapshot_id: str
    graph_id: str
    as_of: str
    graph_as_of: str
    rings: tuple[RingMembership, ...]
    links: tuple[ObservedNetworkLink, ...]
    ambiguous_transfers: tuple[AmbiguousTransfer, ...]
    observed_transfers: tuple[ObservedTransfer, ...] = ()


def _ring_memberships(
    candidate_rings: Iterable[Record], snapshot_id: str, graph_account_ids: set[str]
) -> tuple[RingMembership, ...]:
    validate_ring = _validator("ml/candidate-ring").validate
    rings = {}
    for record in candidate_rings:
        validate_ring(record)
        ring_id = record["ring_id"]
        if record["snapshot_id"] != snapshot_id:
            raise ValueError(f"candidate ring {ring_id} belongs to another snapshot")
        if ring_id in rings:
            raise ValueError(f"duplicate Nexus candidate ring: {ring_id}")
        if set(record["account_ids"]) - graph_account_ids:
            raise ValueError(f"candidate ring {ring_id} contains an account outside the graph")
        if not isfinite(record["score"]):
            raise ValueError("candidate score must be finite")
        rings[ring_id] = RingMembership(
            ring_id, tuple(sorted(record["account_ids"])), record["score"],
        )
    return tuple(rings[ring_id] for ring_id in sorted(rings))


def _rings_by_account(rings: tuple[RingMembership, ...]) -> dict[str, list[str]]:
    rings_by_account: dict[str, list[str]] = defaultdict(list)
    for ring in rings:
        for account in ring.account_ids:
            rings_by_account[account].append(ring.ring_id)
    return rings_by_account


def _directed_links(
    rings: tuple[RingMembership, ...], transfers: Iterable[ObservedTransfer]
) -> tuple[tuple[ObservedNetworkLink, ...], tuple[AmbiguousTransfer, ...]]:
    rings_by_account = _rings_by_account(rings)
    by_pair: dict[tuple[str, str], list[ObservedTransfer]] = defaultdict(list)
    ambiguous = []
    for transfer in transfers:
        source = transfer.source_account_id
        target = transfer.destination_account_id
        if source == target:
            continue
        source_rings = rings_by_account.get(source)
        target_rings = rings_by_account.get(target)
        if not source_rings or not target_rings:
            continue
        if len(source_rings) == len(target_rings) == 1:
            if source_rings[0] != target_rings[0]:
                by_pair[source_rings[0], target_rings[0]].append(transfer)
        else:
            ambiguous.append(AmbiguousTransfer(transfer, tuple(source_rings), tuple(target_rings)))

    links = tuple(
        ObservedNetworkLink(source, target, tuple(evidence))
        for (source, target), evidence in sorted(by_pair.items())
    )
    return links, tuple(ambiguous)


def build_observed_links(
    *, snapshot: Record, graph: Record,
    candidate_rings: Iterable[Record], transactions: Iterable[Record],
) -> ObservedNetwork:
    """Build transaction-backed links using the selected graph and its candidate rings."""
    _validator("domain/snapshot").validate(snapshot)
    _validator("domain/graph").validate(graph)
    if snapshot["graph_id"] != graph["graph_id"]:
        raise ValueError("Nexus snapshot graph ID does not match the graph")
    graph_cutoff = _timestamp_key(graph["as_of"])
    if graph_cutoff > _timestamp_key(snapshot["as_of"]):
        raise ValueError("graph cutoff is after the selected Nexus snapshot")

    rings = _ring_memberships(candidate_rings, snapshot["snapshot_id"], set(graph["account_ids"]))
    validate_transaction = _validator("domain/transaction").validate
    ledger = tuple(transactions)
    for record in ledger:
        validate_transaction(record)
    observed = _observed_transfers(graph, ledger, graph_cutoff)
    ordered = sorted(
        observed.values(), key=lambda row: (_timestamp_key(row.timestamp), row.transaction_id),
    )
    links, ambiguous = _directed_links(rings, ordered)
    return ObservedNetwork(
        snapshot_id=snapshot["snapshot_id"], graph_id=graph["graph_id"],
        as_of=snapshot["as_of"], graph_as_of=graph["as_of"],
        rings=rings, links=links, ambiguous_transfers=ambiguous, observed_transfers=tuple(ordered),
    )
