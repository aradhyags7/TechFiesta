"""Measure how observed network activity changes across historical windows."""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from itertools import pairwise

from ..graph_structure import directed_layer_count
from ..spectra.inputs import ObservedTransfer, _timestamp_key
from .snapshots import HistoricalSnapshot


@dataclass(frozen=True)
class SnapshotMetrics:
    snapshot: HistoricalSnapshot
    account_ids: tuple[str, ...]
    value_by_currency_minor: dict[str, int]
    directed_edge_count: int
    density: float
    layer_count: int
    _scoped_transfers: tuple[ObservedTransfer, ...] | None = None

    @property
    def observed_transfers(self) -> tuple[ObservedTransfer, ...]:
        """Return the transfers used by the metrics for this snapshot."""
        if self._scoped_transfers is None:
            return self.snapshot.observed_transfers
        return self._scoped_transfers

    @property
    def account_count(self) -> int:
        return len(self.account_ids)

    @property
    def transaction_count(self) -> int:
        return len(self.observed_transfers)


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


def snapshot_metrics(
    snapshot: HistoricalSnapshot, *, member_accounts: frozenset[str] | None = None,
) -> SnapshotMetrics:
    """Summarize observed activity in one prepared transaction window."""
    transfers = snapshot.observed_transfers
    scoped_transfers = None
    if member_accounts is not None:
        scoped_transfers = tuple(
            transfer for transfer in transfers
            if transfer.source_account_id in member_accounts or transfer.destination_account_id in member_accounts
        )
        transfers = scoped_transfers

    accounts = set()
    edges = set()
    totals: Counter[str] = Counter()
    for transfer in transfers:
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
        layer_count=directed_layer_count(account_ids, edges),
        _scoped_transfers=scoped_transfers,
    )


def compute_evolution(
    snapshots: Iterable[HistoricalSnapshot], *,
    members_by_snapshot: Mapping[str, frozenset[str]] | None = None,
) -> NetworkEvolution:
    """Compute metrics and adjacent-window changes for one chronological series."""
    ordered = sorted(snapshots, key=lambda snapshot: _timestamp_key(snapshot.as_of))
    snapshot_ids = {snapshot.snapshot_id for snapshot in ordered}
    if len(snapshot_ids) != len(ordered):
        raise ValueError("duplicate snapshot ID in evolution series")
    if any(
        _timestamp_key(before.as_of) == _timestamp_key(after.as_of)
        for before, after in pairwise(ordered)
    ):
        raise ValueError("multiple evolution snapshots share the same cutoff")

    if members_by_snapshot is None:
        metrics = tuple(map(snapshot_metrics, ordered))
    else:
        if members_by_snapshot.keys() != snapshot_ids:
            raise ValueError("evolution membership must cover the supplied snapshots")
        metrics = tuple(
            snapshot_metrics(snapshot, member_accounts=members_by_snapshot[snapshot.snapshot_id])
            for snapshot in ordered
        )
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
