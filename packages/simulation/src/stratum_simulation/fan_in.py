"""Generate a controlled fan-in fixture with withheld evaluation truth."""

from dataclasses import replace
from datetime import datetime, timezone
from random import Random
from typing import Literal, TypedDict

from .accounts import generate_accounts
from .transactions import Transaction, _transaction_at, generate_transactions


SENDER_COUNT = 3


class GroundTruth(TypedDict):
    schema_version: Literal["1.0.0"]
    scenario_id: str
    ring_ids: list[str]
    transaction_ids: list[str]


def generate_fan_in(
    *,
    dataset_id: str,
    seed: int,
    account_count: int,
    event_count: int,
    start_time: datetime,
    currency: str,
) -> tuple[list[Transaction], GroundTruth]:
    """Generate one fan-in pattern within a stream of event_count transfers."""
    if type(event_count) is not int or event_count < SENDER_COUNT:
        raise ValueError(f"event_count must be an integer of at least {SENDER_COUNT}")
    if type(account_count) is not int or account_count <= SENDER_COUNT:
        raise ValueError(f"account_count must be an integer of at least {SENDER_COUNT + 1}")

    accounts = generate_accounts(
        dataset_id=dataset_id, seed=seed, account_count=account_count
    )
    eligible = [
        index
        for index, account in enumerate(accounts)
        if account.opening_balance_minor >= 2
    ]
    if len(eligible) < SENDER_COUNT:
        raise ValueError("fan-in requires three accounts with at least two minor units each")

    rng = Random(seed)
    senders = rng.sample(eligible, SENDER_COUNT)
    recipient = rng.choice(
        [index for index in range(account_count) if index not in senders]
    )
    slots = sorted(rng.sample(range(event_count), SENDER_COUNT))
    planted: dict[int, tuple[str, str, int]] = {}
    for slot, sender in zip(slots, senders, strict=True):
        account = accounts[sender]
        amount = rng.randint(1, account.opening_balance_minor // 2)
        planted[slot] = (account.account_id, accounts[recipient].account_id, amount)
        # Reserve planted debits before drawing background transfers. The
        # background also omits planted credits from its available balances.
        accounts[sender] = replace(
            account, opening_balance_minor=account.opening_balance_minor - amount
        )

    background = iter(
        generate_transactions(
            accounts,
            seed=rng.getrandbits(64),
            event_count=event_count - SENDER_COUNT,
            start_time=start_time,
            currency=currency,
        )
    )
    start_utc = start_time.astimezone(timezone.utc)
    transactions: list[Transaction] = []
    for index in range(event_count):
        if index in planted:
            source_id, destination_id, amount = planted[index]
        else:
            transfer = next(background)
            source_id = transfer["source_account_id"]
            destination_id = transfer["destination_account_id"]
            amount = transfer["amount_minor"]
        transactions.append(
            _transaction_at(
                index=index,
                start_utc=start_utc,
                dataset_id=dataset_id,
                source_account_id=source_id,
                destination_account_id=destination_id,
                amount_minor=amount,
                currency=currency,
            )
        )

    truth: GroundTruth = {
        "schema_version": "1.0.0",
        "scenario_id": "fan-in",
        "ring_ids": ["ring-01"],
        "transaction_ids": [transactions[slot]["transaction_id"] for slot in slots],
    }
    return transactions, truth
