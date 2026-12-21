"""Measure how observed network activity changes across historical windows."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from graphlib import TopologicalSorter
from itertools import pairwise

from ..spectra.inputs import _timestamp_key
from .snapshots import HistoricalSnapshot


@dataclass(frozen=True)
class SnapshotMetrics:
    snapshot: HistoricalSnapshot
    account_ids: tuple[str, ...]
    value_by_currency_minor: dict[str, int]
    directed_edge_count: int
    density: float
    layer_count: int

    @property
    def account_count(self) -> int:
        return len(self.account_ids)

    @property
    def transaction_count(self) -> int:
        return len(self.snapshot.observed_transfers)


@dataclass(frozen=True)
class SnapshotChange:
    previous: SnapshotMetrics
    current: SnapshotMetrics
    new_accounts: tuple[str, ...]
    reactivated_accounts: tuple[str, ...]
    inactive_accounts: tuple[str, ...]
    value_change_by_currency_minor: dict[str, int]

    @property
    def account_count_change(self) -> int:
        return self.current.account_count - self.previous.account_count

    @property
    def transaction_count_change(self) -> int:
        return self.current.transaction_count - self.previous.transaction_count

    @property
    def density_change(self) -> float:
        return self.current.density - self.previous.density

    @property
    def layer_count_change(self) -> int:
        return self.current.layer_count - self.previous.layer_count


@dataclass(frozen=True)
class NetworkEvolution:
    snapshots: tuple[SnapshotMetrics, ...]
    changes: tuple[SnapshotChange, ...]


def _layers(accounts: tuple[str, ...], edges: set[tuple[str, str]]) -> int:
    successors: dict[str, set[str]] = {account: set() for account in accounts}
    predecessors: dict[str, set[str]] = {account: set() for account in accounts}
    for source, target in edges:
        successors[source].add(target)
        predecessors[target].add(source)

    # Kosaraju's algorithm groups accounts that can reach each other.
    visited = set()
    finished = []
    for account in accounts:
        if account in visited:
            continue
        visited.add(account)
        stack = [(account, iter(successors[account]))]
        while stack:
            current, neighbors = stack[-1]
            neighbor = next(neighbors, None)
            if neighbor is None:
                finished.append(current)
                stack.pop()
            elif neighbor not in visited:
                visited.add(neighbor)
                stack.append((neighbor, iter(successors[neighbor])))

    component: dict[str, str] = {}
    for account in reversed(finished):
        if account in component:
            continue
        component[account] = account
        pending = [account]
        while pending:
            for neighbor in predecessors[pending.pop()]:
                if neighbor not in component:
                    component[neighbor] = account
                    pending.append(neighbor)

    upstream: dict[str, set[str]] = {group: set() for group in component.values()}
    for source, target in edges:
        if component[source] != component[target]:
            upstream[component[target]].add(component[source])
    depths: dict[str, int] = {}
    for group in TopologicalSorter(upstream).static_order():
        depths[group] = 1 + max((depths[parent] for parent in upstream[group]), default=0)
    return max(depths.values(), default=0)


def snapshot_metrics(snapshot: HistoricalSnapshot) -> SnapshotMetrics:
    """Summarize observed activity in one prepared transaction window."""
    accounts = set()
    edges = set()
    totals: Counter[str] = Counter()
    for transfer in snapshot.observed_transfers:
        source = transfer.source_account_id
        target = transfer.destination_account_id
        accounts.update((source, target))
        totals[transfer.currency] += transfer.amount_minor
        if source != target:
            edges.add((source, target))

    account_ids = tuple(sorted(accounts))
    possible_edges = len(account_ids) * (len(account_ids) - 1)
    return SnapshotMetrics(
        snapshot=snapshot,
        account_ids=account_ids,
        value_by_currency_minor=dict(sorted(totals.items())),
        directed_edge_count=len(edges),
        density=len(edges) / possible_edges if possible_edges else 0.0,
        layer_count=_layers(account_ids, edges),
    )


def compute_evolution(snapshots: Iterable[HistoricalSnapshot]) -> NetworkEvolution:
    """Compute metrics and adjacent-window changes for one chronological series."""
    ordered = sorted(snapshots, key=lambda snapshot: _timestamp_key(snapshot.as_of))
    if len({snapshot.snapshot_id for snapshot in ordered}) != len(ordered):
        raise ValueError("duplicate snapshot ID in evolution series")
    if any(
        _timestamp_key(before.as_of) == _timestamp_key(after.as_of)
        for before, after in pairwise(ordered)
    ):
        raise ValueError("multiple evolution snapshots share the same cutoff")

    metrics = tuple(map(snapshot_metrics, ordered))
    changes = []
    seen = set(metrics[0].account_ids) if metrics else set()
    for previous, current in pairwise(metrics):
        was_active = set(previous.account_ids)
        is_active = set(current.account_ids)
        activated = is_active - was_active
        previous_totals = previous.value_by_currency_minor
        current_totals = current.value_by_currency_minor
        changes.append(SnapshotChange(
            previous=previous,
            current=current,
            new_accounts=tuple(sorted(activated - seen)),
            reactivated_accounts=tuple(sorted(activated & seen)),
            inactive_accounts=tuple(sorted(was_active - is_active)),
            value_change_by_currency_minor={
                currency: current_totals.get(currency, 0) - previous_totals.get(currency, 0)
                for currency in sorted(previous_totals.keys() | current_totals.keys())
            },
        ))
        seen.update(is_active)
    return NetworkEvolution(metrics, tuple(changes))
