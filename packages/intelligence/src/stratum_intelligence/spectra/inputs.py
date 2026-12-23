"""Join v1 Spectra inputs while retaining observed and attributed flows."""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any


Record = Mapping[str, Any]


@dataclass(frozen=True)
class ObservedTransfer:
    transaction_id: str
    dataset_id: str
    source_account_id: str
    destination_account_id: str
    amount_minor: int
    currency: str
    timestamp: str


@dataclass(frozen=True)
class AttributedTransfer:
    allocation_id: str
    transaction: ObservedTransfer
    amount_minor: int


@dataclass(frozen=True)
class FlowHypothesis:
    run_id: str
    seed_transaction_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    budget_exhausted: bool
    allocations: tuple[AttributedTransfer, ...]


@dataclass(frozen=True)
class SpectraInputs:
    ring_id: str
    snapshot_id: str
    graph_id: str
    as_of: str
    ring_account_ids: tuple[str, ...]
    candidate_score: float
    observed_transfers: tuple[ObservedTransfer, ...]
    hypotheses: tuple[FlowHypothesis, ...]


def _timestamp_key(value: str) -> tuple[datetime, str]:
    # Compare UTC seconds first, then the full fraction. Parsing into a
    # datetime alone would truncate fractions beyond six decimal places.
    seconds = datetime.fromisoformat(value).replace(microsecond=0)
    fraction = value.removesuffix("Z").partition(".")[2].rstrip("0")
    return seconds, fraction


def _index_records(
    records: Iterable[Record], kind: str, *fields: str
) -> dict[tuple[str, ...], Record]:
    index: dict[tuple[str, ...], Record] = {}
    for record in records:
        if record["schema_version"] != "1.0.0":
            raise ValueError(f"{kind} must use schema version 1.0.0")
        key = tuple(record[field] for field in fields)
        if key in index:
            raise ValueError(f"duplicate {kind}: {key}")
        index[key] = record
    return index


def _observed_transfers(
    graph: Record, records: Iterable[Record], cutoff: tuple[datetime, str]
) -> dict[str, ObservedTransfer]:
    rows = _index_records(records, "transaction ID", "transaction_id")
    account_ids = set(graph["account_ids"])
    observed: dict[str, ObservedTransfer] = {}
    for transaction_id in graph["transaction_ids"]:
        row = rows.get((transaction_id,))
        if row is None:
            raise ValueError(f"missing graph transaction: {transaction_id}")
        timestamp = row["timestamp"]
        if _timestamp_key(timestamp) > cutoff:
            raise ValueError(f"transaction {transaction_id} is after the graph cutoff")
        if {row["source_account_id"], row["destination_account_id"]} - account_ids:
            raise ValueError(f"transaction {transaction_id} uses an account outside the graph")
        observed[transaction_id] = ObservedTransfer(
            transaction_id=transaction_id,
            dataset_id=row["dataset_id"],
            source_account_id=row["source_account_id"],
            destination_account_id=row["destination_account_id"],
            amount_minor=row["amount_minor"],
            currency=row["currency"],
            timestamp=timestamp,
        )
    if len({transfer.dataset_id for transfer in observed.values()}) > 1:
        raise ValueError("snapshot graph transactions must come from one dataset")
    return observed


def load_spectra_inputs(
    *,
    candidate_ring: Record,
    snapshot: Record,
    graph: Record,
    transactions: Iterable[Record],
    requests: Iterable[Record],
    results: Iterable[Record],
    allocations: Iterable[Record],
) -> SpectraInputs:
    """Join schema-validated v1 records for one candidate ring and snapshot."""
    records = (("candidate ring", candidate_ring), ("snapshot", snapshot), ("graph", graph))
    for kind, record in records:
        if record["schema_version"] != "1.0.0":
            raise ValueError(f"{kind} must use schema version 1.0.0")
    ring_id = candidate_ring["ring_id"]
    snapshot_id = snapshot["snapshot_id"]
    if candidate_ring["snapshot_id"] != snapshot_id:
        raise ValueError("candidate ring snapshot ID does not match the snapshot")
    if snapshot["graph_id"] != graph["graph_id"]:
        raise ValueError("snapshot graph ID does not match the graph")
    if set(candidate_ring["account_ids"]) - set(graph["account_ids"]):
        raise ValueError("candidate ring contains an account outside the graph")
    as_of = snapshot["as_of"]
    graph_cutoff = _timestamp_key(graph["as_of"])
    if graph_cutoff > _timestamp_key(as_of):
        raise ValueError("graph cutoff is after the selected snapshot")

    observed = _observed_transfers(graph, transactions, graph_cutoff)
    requests_by_run = _index_records(requests, "AFCE request run ID", "run_id")
    results_by_run = _index_records(results, "AFCE result run ID", "run_id")
    remaining_allocations = _index_records(
        allocations, "flow allocation", "run_id", "allocation_id"
    )
    if requests_by_run.keys() != results_by_run.keys():
        raise ValueError("each AFCE run must have a matching request and result")

    hypotheses = []
    for (run_id,), request in requests_by_run.items():
        result = results_by_run[(run_id,)]
        if request["ring_id"] != ring_id:
            raise ValueError(f"AFCE request {run_id} belongs to another candidate ring")
        if request["snapshot_id"] != snapshot_id or result["snapshot_id"] != snapshot_id:
            raise ValueError(f"AFCE run {run_id} belongs to another snapshot")
        if set(request["seed_transaction_ids"]) - observed.keys():
            raise ValueError(f"AFCE run {run_id} references a seed outside the snapshot graph")

        joined = []
        attributed_totals: dict[str, int] = defaultdict(int)
        for allocation_id in result["allocation_ids"]:
            allocation = remaining_allocations.pop((run_id, allocation_id), None)
            if allocation is None:
                raise ValueError(f"missing allocation {allocation_id} for AFCE run {run_id}")
            transaction_id = allocation["transaction_id"]
            transaction = observed.get(transaction_id)
            if transaction is None:
                raise ValueError(
                    f"allocation {allocation_id} references a transaction outside the graph"
                )
            if allocation["currency"] != transaction.currency:
                raise ValueError(f"allocation {allocation_id} currency differs from its transaction")
            attributed_totals[transaction_id] += allocation["amount_minor"]
            if attributed_totals[transaction_id] > transaction.amount_minor:
                raise ValueError(f"allocations for {transaction_id} exceed capacity in run {run_id}")
            joined.append(
                AttributedTransfer(allocation_id, transaction, allocation["amount_minor"])
            )
        hypotheses.append(
            FlowHypothesis(
                run_id=run_id,
                seed_transaction_ids=tuple(request["seed_transaction_ids"]),
                evidence_ids=tuple(result["evidence_ids"]),
                budget_exhausted=result["budget_exhausted"],
                allocations=tuple(joined),
            )
        )
    if remaining_allocations:
        raise ValueError(f"unreferenced flow allocation: {next(iter(remaining_allocations))}")

    return SpectraInputs(
        ring_id=ring_id,
        snapshot_id=snapshot_id,
        graph_id=graph["graph_id"],
        as_of=as_of,
        ring_account_ids=tuple(candidate_ring["account_ids"]),
        candidate_score=candidate_ring["score"],
        observed_transfers=tuple(
            sorted(
                observed.values(),
                key=lambda transfer: (_timestamp_key(transfer.timestamp), transfer.transaction_id),
            )
        ),
        hypotheses=tuple(hypotheses),
    )
