"""Select one controlled Stratum Lab scenario for a synthetic dataset."""

from dataclasses import replace
from datetime import datetime
from random import Random
from typing import NamedTuple

from .accounts import generate_accounts
from .fan_in import generate_fan_in
from .scenario_stream import GroundTruth, ScheduledTransfer, assemble_scenario
from .transactions import Transaction, generate_transactions


class Transfer(NamedTuple):
    source: int
    destination: int
    units: int = 1
    labeled: bool = True


PATTERNS = {
    "fan-out": (Transfer(0, 1), Transfer(0, 2), Transfer(0, 3)),
    "gather-scatter": (
        Transfer(0, 3), Transfer(1, 3), Transfer(2, 3), Transfer(3, 4), Transfer(3, 5, 2),
    ),
    "scatter-gather": (
        Transfer(0, 1), Transfer(0, 2), Transfer(0, 3),
        Transfer(1, 4), Transfer(2, 4), Transfer(3, 4),
    ),
    "multi-layer-chain": (Transfer(0, 1), Transfer(1, 2), Transfer(2, 3), Transfer(3, 4)),
    "circular-network": (Transfer(0, 1), Transfer(1, 2), Transfer(2, 0)),
    "connected-networks": (
        Transfer(0, 2), Transfer(1, 2), Transfer(2, 3, 2), Transfer(3, 4), Transfer(3, 5),
    ),
    "merchant-exposure": (Transfer(0, 1, 2), Transfer(1, 2), Transfer(1, 3, labeled=False)),
    "gradual-emergence": (
        Transfer(0, 1),
        Transfer(0, 1), Transfer(1, 2),
        Transfer(0, 1), Transfer(1, 2), Transfer(2, 3),
    ),
}
SCENARIO_IDS = ("normal", "fan-in", *PATTERNS)


def _opening_requirements(pattern: tuple[Transfer, ...], role_count: int) -> list[int]:
    """Find the opening units needed to fund every prefix of the pattern."""
    required = [0] * role_count
    net = [0] * role_count
    for transfer in pattern:
        net[transfer.source] -= transfer.units
        net[transfer.destination] += transfer.units
        required[transfer.source] = max(required[transfer.source], -net[transfer.source])
    return required


def _event_slots(scenario_id: str, event_count: int, size: int, rng: Random) -> list[int]:
    if scenario_id == "gradual-emergence":
        width = event_count // 3
        return [
            *rng.sample(range(width), 1),
            *sorted(rng.sample(range(width, 2 * width), 2)),
            *sorted(rng.sample(range(2 * width, event_count), 3)),
        ]
    return sorted(rng.sample(range(event_count), size))


def generate_scenario(
    scenario_id: str,
    *,
    dataset_id: str,
    seed: int,
    account_count: int,
    event_count: int,
    start_time: datetime,
    currency: str,
) -> tuple[list[Transaction], GroundTruth]:
    """Return ingestion transactions and the independently held v1 truth."""
    if scenario_id == "fan-in":
        return generate_fan_in(
            dataset_id=dataset_id,
            seed=seed,
            account_count=account_count,
            event_count=event_count,
            start_time=start_time,
            currency=currency,
        )
    if scenario_id not in SCENARIO_IDS:
        raise ValueError(f"unknown scenario_id: {scenario_id}")
    accounts = generate_accounts(
        dataset_id=dataset_id, seed=seed, account_count=account_count
    )
    if scenario_id == "normal":
        return generate_transactions(
            accounts,
            seed=seed,
            event_count=event_count,
            start_time=start_time,
            currency=currency,
        ), {
            "schema_version": "1.0.0",
            "scenario_id": scenario_id,
            "ring_ids": [],
            "transaction_ids": [],
        }

    pattern = PATTERNS[scenario_id]
    role_count = 1 + max(max(transfer.source, transfer.destination) for transfer in pattern)
    min_events = 9 if scenario_id == "gradual-emergence" else len(pattern)
    if type(event_count) is not int or event_count < min_events:
        raise ValueError(f"{scenario_id} requires event_count of at least {min_events}")
    if account_count < role_count:
        raise ValueError(f"{scenario_id} requires account_count of at least {role_count}")

    rng = Random(seed)
    required = _opening_requirements(pattern, role_count)
    available = list(range(account_count))
    rng.shuffle(available)
    participants: dict[int, int] = {}
    for role in sorted(range(role_count), key=required.__getitem__, reverse=True):
        for index in available:
            if accounts[index].opening_balance_minor >= 2 * required[role]:
                participants[role] = index
                available.remove(index)
                break
        else:
            raise ValueError(f"opening balances cannot fund {scenario_id}")

    unit_amount = rng.randint(
        1,
        min(
            accounts[participants[role]].opening_balance_minor // (2 * units)
            for role, units in enumerate(required)
            if units
        ),
    )
    # Reserve only the opening liquidity needed by the full ordered pattern.
    # Later scheduled credits can fund later scheduled debits.
    for role, index in participants.items():
        account = accounts[index]
        accounts[index] = replace(
            account,
            opening_balance_minor=account.opening_balance_minor - required[role] * unit_amount,
        )

    slots = _event_slots(scenario_id, event_count, len(pattern), rng)
    scheduled = {
        slot: ScheduledTransfer(
            accounts[participants[transfer.source]].account_id,
            accounts[participants[transfer.destination]].account_id,
            transfer.units * unit_amount,
            transfer.labeled,
        )
        for slot, transfer in zip(slots, pattern, strict=True)
    }
    rings = ["ring-01", "ring-02"] if scenario_id == "connected-networks" else ["ring-01"]
    return assemble_scenario(
        accounts,
        scheduled,
        scenario_id=scenario_id,
        ring_ids=rings,
        seed=rng.getrandbits(64),
        event_count=event_count,
        start_time=start_time,
        currency=currency,
    )
