"""Prepare observed transaction windows for Chronos historical analysis."""

from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from ..spectra.inputs import ObservedTransfer, Record, _timestamp_key
from ..spectra.pipeline import _validator


@dataclass(frozen=True)
class HistoricalSnapshot:
    snapshot_id: str
    graph_id: str
    as_of: str
    window_start: str
    observed_transfers: tuple[ObservedTransfer, ...]


def daily_snapshot_records(start: date, end: date, *, prefix: str) -> tuple[dict[str, str], ...]:
    """Generate synthetic v1 snapshot records at UTC midnight on each date."""
    if end < start:
        raise ValueError("end date must be on or after start date")
    if not prefix:
        raise ValueError("daily snapshot ID prefix must be nonempty")

    records = []
    for offset in range((end - start).days + 1):
        day = (start + timedelta(days=offset)).isoformat()
        records.append({
            "schema_version": "1.0.0",
            "snapshot_id": f"{prefix}-snapshot-{day}",
            "graph_id": f"{prefix}-graph-{day}",
            "as_of": f"{day}T00:00:00Z",
        })
    return tuple(records)


def prepare_snapshots(
    transactions: Iterable[Record],
    snapshots: Iterable[Record],
    *,
    window_days: int = 7,
) -> tuple[HistoricalSnapshot, ...]:
    """Slice a single dataset's ledger at each cutoff, ordered by time and ID.

    A window includes transfers strictly after its start and at or before the
    cutoff. Callers supply any source visibility or graph membership constraints
    through the input ledger. The graph ID is retained as source provenance.
    """
    if type(window_days) is not int or window_days <= 0:
        raise ValueError("window_days must be a positive integer")
    window = timedelta(days=window_days)

    validate_transaction = _validator("domain/transaction").validate
    transaction_ids = set()
    dataset_ids = set()
    transfers = []
    for record in transactions:
        validate_transaction(record)
        transaction_id = record["transaction_id"]
        if transaction_id in transaction_ids:
            raise ValueError(f"duplicate transaction ID: {transaction_id}")
        transaction_ids.add(transaction_id)
        dataset_ids.add(record["dataset_id"])
        transfer = ObservedTransfer(
            transaction_id=transaction_id,
            dataset_id=record["dataset_id"],
            source_account_id=record["source_account_id"],
            destination_account_id=record["destination_account_id"],
            amount_minor=int(record["amount_minor"]),
            currency=record["currency"],
            timestamp=record["timestamp"],
        )
        transfers.append((_timestamp_key(transfer.timestamp), transfer))
    if len(dataset_ids) > 1:
        raise ValueError("historical transactions must come from one dataset")
    transfers.sort(key=lambda item: (item[0], item[1].transaction_id))
    times = [timestamp for timestamp, _ in transfers]
    ordered = tuple(transfer for _, transfer in transfers)

    validate_snapshot = _validator("domain/snapshot").validate
    snapshot_ids = set()
    prepared = []
    for record in snapshots:
        validate_snapshot(record)
        snapshot_id = record["snapshot_id"]
        if snapshot_id in snapshot_ids:
            raise ValueError(f"duplicate snapshot ID: {snapshot_id}")
        snapshot_ids.add(snapshot_id)
        as_of = record["as_of"]
        cutoff = _timestamp_key(as_of)
        start_date = date.fromisoformat(as_of[:10]) - window
        window_start = start_date.isoformat() + as_of[10:]
        first = bisect_right(times, _timestamp_key(window_start))
        last = bisect_right(times, cutoff)
        snapshot = HistoricalSnapshot(
            snapshot_id=snapshot_id,
            graph_id=record["graph_id"],
            as_of=as_of,
            window_start=window_start,
            observed_transfers=ordered[first:last],
        )
        prepared.append((cutoff, snapshot))
    prepared.sort(key=lambda item: (item[0], item[1].snapshot_id))
    return tuple(snapshot for _, snapshot in prepared)
