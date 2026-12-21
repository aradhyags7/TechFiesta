"""Build historical ML inputs from a canonical transaction batch."""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any


_UTC_TIMESTAMP = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?Z")


def utc_timestamp_key(timestamp: str) -> tuple[datetime, str]:
    """Return a comparable key without discarding fractional seconds."""
    match = _UTC_TIMESTAMP.fullmatch(timestamp)
    if match is None:
        raise ValueError(f"Expected a UTC timestamp ending in Z: {timestamp!r}")
    whole_seconds, fraction = match.groups()
    # Compare fractional digits directly so a cutoff can distinguish sub-microsecond events.
    return datetime.fromisoformat(whole_seconds), (fraction or "").rstrip("0")


@dataclass(frozen=True, slots=True)
class Transfer:
    transaction_id: str
    source_account_id: str
    destination_account_id: str
    amount_minor: int
    currency: str
    timestamp: str
    channel: str | None


@dataclass(frozen=True, slots=True)
class TransactionSnapshot:
    snapshot_id: str
    dataset_id: str
    as_of: str
    transfers: tuple[Transfer, ...]


def build_transaction_snapshot(
    transactions: Iterable[Mapping[str, Any]],
    *,
    snapshot_id: str,
    dataset_id: str,
    as_of: str,
) -> TransactionSnapshot:
    """Project validated v1 records onto an inclusive event-time cutoff.

    The caller supplies a canonical, single-dataset batch. When observation
    times are available, upstream must also restrict the batch to events
    known by the cutoff. Tied timestamps carry no causal ordering.
    """
    cutoff = utc_timestamp_key(as_of)
    visible = {}
    for record in transactions:
        if record["schema_version"] != "1.0.0" or record["dataset_id"] != dataset_id:
            raise ValueError("Snapshot requires v1 transaction records from its own dataset")
        timestamp = record["timestamp"]
        event_time = utc_timestamp_key(timestamp)
        if event_time > cutoff:
            continue

        transaction_id = record["transaction_id"]
        transfer = Transfer(
            transaction_id=transaction_id,
            source_account_id=record["source_account_id"],
            destination_account_id=record["destination_account_id"],
            amount_minor=record["amount_minor"],
            currency=record["currency"],
            timestamp=timestamp,
            channel=record.get("channel"),
        )
        entry = (event_time, transfer)
        if visible.setdefault(transaction_id, entry) != entry:
            raise ValueError(f"Conflicting records for transaction {transaction_id!r}")

    ordered = sorted(visible.values(), key=lambda entry: (entry[0], entry[1].transaction_id))
    return TransactionSnapshot(snapshot_id, dataset_id, as_of, tuple(transfer for _, transfer in ordered))
