"""Combine independent Stratum Lab scenarios into one synthetic dataset."""

from collections.abc import Sequence
from datetime import datetime
from random import Random

from .accounts import ACCOUNT_ID_SPACE
from .scenario_stream import GroundTruth
from .scenarios import SCENARIO_IDS, generate_scenario
from .transactions import Transaction


def generate_combined(
    scenario_ids: Sequence[str],
    *,
    dataset_id: str,
    seed: int,
    account_count: int,
    event_count: int,
    start_time: datetime,
    currency: str,
) -> tuple[list[Transaction], list[GroundTruth]]:
    """Build one stream using the supplied account and event counts per scenario."""
    if type(seed) is not int or seed < 0:
        raise ValueError("seed must be a non-negative integer")
    selected = set(scenario_ids)
    if not selected or len(selected) != len(scenario_ids):
        raise ValueError("select one or more distinct scenarios")
    if unknown := selected.difference(SCENARIO_IDS):
        raise ValueError(f"unknown scenario IDs: {', '.join(sorted(unknown))}")

    rng = Random(seed)
    events: list[tuple[str, Transaction]] = []
    truths: list[GroundTruth] = []
    for scenario_id in SCENARIO_IDS:
        scenario_seed = rng.getrandbits(64)
        if scenario_id not in selected:
            continue
        transactions, truth = generate_scenario(
            scenario_id,
            dataset_id=dataset_id,
            seed=scenario_seed,
            account_count=account_count,
            event_count=event_count,
            start_time=start_time,
            currency=currency,
        )
        events.extend((scenario_id, transaction) for transaction in transactions)
        truths.append(truth)

    # Keep scenarios' account sets disjoint and use opaque, dataset-wide IDs.
    account_keys = dict.fromkeys(
        (scenario_id, account_id)
        for scenario_id, transaction in events
        for account_id in (
            transaction["source_account_id"], transaction["destination_account_id"]
        )
    )
    account_ids = {
        key: f"acct-{number:012x}"
        for key, number in zip(
            account_keys, rng.sample(ACCOUNT_ID_SPACE, len(account_keys)), strict=True
        )
    }
    # Randomize the order of simultaneous events without reordering events
    # within a scenario, which has at most one transfer per timestamp.
    rng.shuffle(events)
    events.sort(key=lambda entry: entry[1]["timestamp"])

    combined: list[Transaction] = []
    transaction_ids: dict[tuple[str, str], str] = {}
    for index, (scenario_id, transaction) in enumerate(events, start=1):
        new_id = f"tx-{index:08x}"
        transaction_ids[scenario_id, transaction["transaction_id"]] = new_id
        record = transaction.copy()
        record["transaction_id"] = new_id
        record["source_account_id"] = account_ids[scenario_id, transaction["source_account_id"]]
        record["destination_account_id"] = account_ids[
            scenario_id, transaction["destination_account_id"]
        ]
        combined.append(record)

    ring_count = 0
    for truth in truths:
        truth["transaction_ids"] = [
            transaction_ids[truth["scenario_id"], old_id]
            for old_id in truth["transaction_ids"]
        ]
        rings = len(truth["ring_ids"])
        truth["ring_ids"] = [
            f"ring-{index:02d}" for index in range(ring_count + 1, ring_count + rings + 1)
        ]
        ring_count += rings

    return combined, truths
