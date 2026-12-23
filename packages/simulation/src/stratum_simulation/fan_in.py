"""Generate a controlled fan-in fixture with withheld evaluation truth."""

from dataclasses import replace
from datetime import datetime
from random import Random

from .accounts import generate_accounts
from .scenario_stream import GroundTruth, ScheduledTransfer, assemble_scenario
from .transactions import Transaction


SENDER_COUNT = 3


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
    planted: dict[int, ScheduledTransfer] = {}
    for slot, sender in zip(slots, senders, strict=True):
        account = accounts[sender]
        amount = rng.randint(1, account.opening_balance_minor // 2)
        planted[slot] = ScheduledTransfer(account.account_id, accounts[recipient].account_id, amount)
        # Reserve planted debits before drawing background transfers. The
        # background also omits planted credits from its available balances.
        accounts[sender] = replace(
            account, opening_balance_minor=account.opening_balance_minor - amount
        )

    return assemble_scenario(
        accounts,
        planted,
        scenario_id="fan-in",
        ring_ids=["ring-01"],
        seed=rng.getrandbits(64),
        event_count=event_count,
        start_time=start_time,
        currency=currency,
    )
