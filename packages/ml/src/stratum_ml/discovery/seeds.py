"""Observed seed hints for the ML-to-AFCE handoff."""

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta

from stratum_ml.discovery.leiden import CandidateRingBatch
from stratum_ml.graphs.account_graph import AccountGraph
from stratum_ml.graphs.snapshot import utc_timestamp_key


@dataclass(frozen=True, slots=True)
class RingSeedHints:
    snapshot_id: str
    ring_id: str
    seed_transaction_ids: tuple[str, ...]
    has_supported_seed: bool = False

    def as_afce_request(self, *, run_id: str, max_states: int) -> dict[str, str | list[str] | int]:
        """Materialize a v1 request using the caller's run ID and state budget."""
        if not run_id.strip():
            raise ValueError("A run ID is required")
        if type(max_states) is not int or max_states < 1:
            raise ValueError("max_states must be a positive integer")
        if not self.seed_transaction_ids:
            raise ValueError(f"Ring {self.ring_id!r} has no observed seed transactions")
        return {
            "schema_version": "1.0.0",
            "run_id": run_id,
            "snapshot_id": self.snapshot_id,
            "ring_id": self.ring_id,
            "seed_transaction_ids": list(self.seed_transaction_ids),
            "max_states": max_states,
        }


def suggest_seed_transactions(
    graph: AccountGraph, batch: CandidateRingBatch, *, max_seeds: int = 1, max_forward_gap_seconds: int = 600
) -> tuple[RingSeedHints, ...]:
    """Rank seeds with a plausible next transfer ahead of unlinked receipts."""
    if type(max_seeds) is not int or max_seeds < 1:
        raise ValueError("max_seeds must be a positive integer")
    if type(max_forward_gap_seconds) is not int or max_forward_gap_seconds < 1:
        raise ValueError("max_forward_gap_seconds must be a positive integer")
    gap = timedelta(seconds=max_forward_gap_seconds)
    if (
        graph.dataset_id != batch.dataset_id
        or graph.snapshot_id != batch.snapshot_id
        or graph.currency != batch.currency
        or graph.feature_version != batch.feature_version
        or utc_timestamp_key(graph.as_of) != utc_timestamp_key(batch.as_of)
    ):
        raise ValueError("Seed hints require the graph used to produce the candidate batch")

    accounts = set(graph.account_ids)
    ring_by_account = {}
    ring_ids = set()
    for ring in batch.rings:
        if ring.ring_id in ring_ids:
            raise ValueError(f"Duplicate candidate ring: {ring.ring_id!r}")
        ring_ids.add(ring.ring_id)
        if ring.snapshot_id != graph.snapshot_id or not set(ring.account_ids) <= accounts:
            raise ValueError(f"Ring {ring.ring_id!r} has accounts or a snapshot outside the graph")
        for account_id in ring.account_ids:
            if account_id in ring_by_account:
                raise ValueError(f"Account {account_id!r} is repeated in the candidate partition")
            ring_by_account[account_id] = ring.ring_id

    # AccountGraph carries timestamp and transaction ID order, including parallel transfers.
    timed_transfers = [
        (transfer, utc_timestamp_key(transfer.timestamp)) for transfer in graph.transfers
        if transfer.source_account_id != transfer.destination_account_id
    ]
    outgoing_times = defaultdict(list)
    for transfer, time in timed_transfers:
        outgoing_times[transfer.source_account_id, transfer.currency].append(time)

    # Buckets order supported boundary, supported internal, then the two fallbacks.
    ranked = {ring.ring_id: ([], [], [], []) for ring in batch.rings}
    for transfer, time in timed_transfers:
        ring_id = ring_by_account.get(transfer.destination_account_id)
        if ring_id is None:
            continue
        outgoing = outgoing_times.get((transfer.destination_account_id, transfer.currency), ())
        next_index = bisect_right(outgoing, time)
        has_continuation = False
        if next_index < len(outgoing):
            seconds, fraction = outgoing[next_index]
            has_continuation = (seconds - time[0], fraction) < (gap, time[1])
        priority = 0 if has_continuation else 2
        if ring_by_account.get(transfer.source_account_id) == ring_id:
            priority += 1
        bucket = ranked[ring_id][priority]
        if len(bucket) < max_seeds:
            bucket.append(transfer.transaction_id)

    hints = []
    for ring in batch.rings:
        ranked_ids = [tx_id for bucket in ranked[ring.ring_id] for tx_id in bucket]
        hints.append(RingSeedHints(graph.snapshot_id, ring.ring_id, tuple(ranked_ids[:max_seeds]),
                                   bool(ranked[ring.ring_id][0] or ranked[ring.ring_id][1])))
    return tuple(hints)
