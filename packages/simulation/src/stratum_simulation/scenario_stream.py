"""Assemble a scenario stream and its separate evaluation labels."""

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Literal, NamedTuple, TypedDict

from .accounts import SyntheticAccount
from .transactions import Transaction, _transaction_at, generate_transactions


class GroundTruth(TypedDict):
    schema_version: Literal["1.0.0"]
    scenario_id: str
    ring_ids: list[str]
    transaction_ids: list[str]


class ScheduledTransfer(NamedTuple):
    source_id: str
    destination_id: str
    amount_minor: int
    labeled: bool = True


def assemble_scenario(
    accounts: Sequence[SyntheticAccount],
    scheduled: Mapping[int, ScheduledTransfer],
    *,
    scenario_id: str,
    ring_ids: list[str],
    seed: int,
    event_count: int,
    start_time: datetime,
    currency: str,
) -> tuple[list[Transaction], GroundTruth]:
    """Merge scheduled transfers with background drawn from reserved balances."""
    background = iter(
        generate_transactions(
            accounts,
            seed=seed,
            event_count=event_count - len(scheduled),
            start_time=start_time,
            currency=currency,
        )
    )
    start_utc = start_time.astimezone(timezone.utc)
    transactions: list[Transaction] = []
    planted_ids: list[str] = []
    for index in range(event_count):
        transfer = scheduled.get(index)
        if transfer is None:
            normal = next(background)
            transfer = ScheduledTransfer(
                normal["source_account_id"],
                normal["destination_account_id"],
                normal["amount_minor"],
                labeled=False,
            )
        transaction = _transaction_at(
            index=index,
            start_utc=start_utc,
            dataset_id=accounts[0].dataset_id,
            source_account_id=transfer.source_id,
            destination_account_id=transfer.destination_id,
            amount_minor=transfer.amount_minor,
            currency=currency,
        )
        transactions.append(transaction)
        if transfer.labeled:
            planted_ids.append(transaction["transaction_id"])

    return transactions, {
        "schema_version": "1.0.0",
        "scenario_id": scenario_id,
        "ring_ids": ring_ids,
        "transaction_ids": planted_ids,
    }
