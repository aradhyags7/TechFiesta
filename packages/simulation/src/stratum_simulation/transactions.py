"""Generate a baseline stream of synthetic transfers."""

import re
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from random import Random
from typing import Literal, TypedDict

from .accounts import SyntheticAccount


MAX_TRANSACTION_AMOUNT_MINOR = 2**53 - 1
EVENT_INTERVAL = timedelta(minutes=1)


class Transaction(TypedDict):
    schema_version: Literal["1.0.0"]
    transaction_id: str
    dataset_id: str
    source_account_id: str
    destination_account_id: str
    amount_minor: int
    currency: str
    timestamp: str


def _transaction_at(
    *,
    index: int,
    start_utc: datetime,
    dataset_id: str,
    source_account_id: str,
    destination_account_id: str,
    amount_minor: int,
    currency: str,
) -> Transaction:
    timestamp = start_utc + index * EVENT_INTERVAL
    return {
        "schema_version": "1.0.0",
        "transaction_id": f"tx-{index + 1:08x}",
        "dataset_id": dataset_id,
        "source_account_id": source_account_id,
        "destination_account_id": destination_account_id,
        "amount_minor": amount_minor,
        "currency": currency,
        "timestamp": timestamp.isoformat().removesuffix("+00:00") + "Z",
    }


def generate_transactions(
    accounts: Sequence[SyntheticAccount],
    *,
    seed: int,
    event_count: int,
    start_time: datetime,
    currency: str,
) -> list[Transaction]:
    """Generate one complete, time-ordered stream for a single dataset."""
    if type(seed) is not int or seed < 0:
        raise ValueError("seed must be a non-negative integer")
    if type(event_count) is not int or event_count < 0:
        raise ValueError("event_count must be a non-negative integer")
    if start_time.utcoffset() is None:
        raise ValueError("start_time must include a time zone")
    if re.fullmatch(r"[A-Z]{3}", currency) is None:
        raise ValueError("currency must be a three-letter uppercase code")
    if event_count == 0:
        return []
    if len(accounts) < 2:
        raise ValueError("at least two accounts are required for transfers")

    dataset_id = accounts[0].dataset_id
    if not dataset_id.strip() or any(a.dataset_id != dataset_id for a in accounts):
        raise ValueError("accounts must belong to one non-blank dataset_id")

    account_ids = [account.account_id for account in accounts]
    if any(not account_id.strip() for account_id in account_ids):
        raise ValueError("account IDs must be non-blank")
    if len(set(account_ids)) != len(account_ids):
        raise ValueError("account IDs must be unique within the dataset")

    balances = [account.opening_balance_minor for account in accounts]
    if any(type(balance) is not int or balance < 0 for balance in balances):
        raise ValueError("opening balances must be non-negative integer minor units")

    funded_accounts = [index for index, balance in enumerate(balances) if balance > 0]
    if not funded_accounts:
        raise ValueError("at least one account must have a positive opening balance")

    rng = Random(seed)
    start_utc = start_time.astimezone(timezone.utc)
    transactions: list[Transaction] = []
    for index in range(event_count):
        sender_slot = rng.randrange(len(funded_accounts))
        sender = funded_accounts[sender_slot]
        recipient = rng.randrange(len(accounts) - 1)
        if recipient >= sender:
            recipient += 1
        amount = rng.randint(1, min(balances[sender], MAX_TRANSACTION_AMOUNT_MINOR))

        balances[sender] -= amount
        if balances[sender] == 0:
            # Swap in the last eligible sender so removal takes constant time.
            funded_accounts[sender_slot] = funded_accounts[-1]
            funded_accounts.pop()
        if balances[recipient] == 0:
            funded_accounts.append(recipient)
        balances[recipient] += amount

        transactions.append(
            _transaction_at(
                index=index,
                start_utc=start_utc,
                dataset_id=dataset_id,
                source_account_id=account_ids[sender],
                destination_account_id=account_ids[recipient],
                amount_minor=amount,
                currency=currency,
            )
        )

    return transactions
