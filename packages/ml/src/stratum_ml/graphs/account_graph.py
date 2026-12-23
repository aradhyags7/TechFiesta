"""Directed account graph inputs for supervised GraphSAGE."""

from dataclasses import dataclass
from math import isfinite

from stratum_ml.features import FEATURE_NAMES, FEATURE_VERSION, AccountFeatureBatch, AccountFeatureRow
from stratum_ml.graphs.snapshot import TransactionSnapshot, Transfer, utc_timestamp_key


EdgeIndex = tuple[tuple[int, ...], tuple[int, ...]]


@dataclass(frozen=True, slots=True)
class AccountGraph:
    dataset_id: str
    snapshot_id: str
    as_of: str
    currency: str
    feature_version: str
    account_rows: tuple[AccountFeatureRow, ...]
    transfers: tuple[Transfer, ...]
    forward_edge_index: EdgeIndex

    @property
    def account_ids(self) -> tuple[str, ...]:
        return tuple(row.account_id for row in self.account_rows)

    @property
    def node_values(self) -> tuple[tuple[int | float, ...], ...]:
        return tuple(tuple(0 if value is None else value for value in row.values) for row in self.account_rows)

    @property
    def missing_mask(self) -> tuple[tuple[bool, ...], ...]:
        return tuple(tuple(value is None for value in row.values) for row in self.account_rows)

    @property
    def reverse_edge_index(self) -> EdgeIndex:
        sources, destinations = self.forward_edge_index
        return destinations, sources


def build_account_graph(snapshot: TransactionSnapshot, features: AccountFeatureBatch) -> AccountGraph:
    """Index the accounts and directed transfers from one historical snapshot.

    Each edge index has one row of source indices and one row of destination
    indices. Edge columns align with original transfer records in snapshot order.
    The reverse index is a separate relation for message passing.
    """
    cutoff = utc_timestamp_key(snapshot.as_of)
    if (
        snapshot.dataset_id != features.dataset_id
        or snapshot.snapshot_id != features.snapshot_id
        or cutoff != utc_timestamp_key(features.as_of)
    ):
        raise ValueError("Graph features must match the snapshot dataset, ID, and cutoff")
    if features.feature_version != FEATURE_VERSION:
        raise ValueError(f"Unsupported feature registry version: {features.feature_version!r}")

    account_rows = tuple(sorted(features.rows, key=lambda row: row.account_id))
    account_indices = {}
    for index, row in enumerate(account_rows):
        if row.account_id in account_indices:
            raise ValueError(f"Duplicate graph account: {row.account_id!r}")
        if len(row.values) != len(FEATURE_NAMES):
            raise ValueError(f"Wrong feature count for account {row.account_id!r}")
        if any(value is not None and not isfinite(value) for value in row.values):
            raise ValueError(f"Non-finite feature for account {row.account_id!r}")
        account_indices[row.account_id] = index

    sources = []
    destinations = []
    transfers = []
    for transfer in snapshot.transfers:
        if transfer.currency != features.currency:
            continue
        if utc_timestamp_key(transfer.timestamp) > cutoff:
            raise ValueError(f"Transaction {transfer.transaction_id!r} is after the graph cutoff")
        try:
            source = account_indices[transfer.source_account_id]
            destination = account_indices[transfer.destination_account_id]
        except KeyError as error:
            raise ValueError(
                f"Missing feature row for account {error.args[0]!r} on transaction {transfer.transaction_id!r}"
            ) from error
        sources.append(source)
        destinations.append(destination)
        transfers.append(transfer)

    return AccountGraph(
        dataset_id=snapshot.dataset_id,
        snapshot_id=snapshot.snapshot_id,
        as_of=snapshot.as_of,
        currency=features.currency,
        feature_version=features.feature_version,
        account_rows=account_rows,
        transfers=tuple(transfers),
        forward_edge_index=(tuple(sources), tuple(destinations)),
    )
