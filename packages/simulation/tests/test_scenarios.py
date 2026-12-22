import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from stratum_simulation.accounts import generate_accounts
from stratum_simulation.fan_in import generate_fan_in
from stratum_simulation.scenarios import SCENARIO_IDS, generate_scenario


SETTINGS = {
    "dataset_id": "synthetic-02",
    "seed": 42,
    "account_count": 6,
    "event_count": 12,
    "start_time": datetime(2026, 1, 1, tzinfo=timezone.utc),
    "currency": "INR",
}
SCHEMAS = Path(__file__).resolve().parents[3] / "contracts/schemas/v1"


@pytest.fixture(scope="module")
def validators():
    return tuple(
        Draft202012Validator(
            json.loads((SCHEMAS / path).read_text(encoding="utf-8")),
            format_checker=Draft202012Validator.FORMAT_CHECKER,
        )
        for path in ("domain/transaction.schema.json", "simulation/ground-truth.schema.json")
    )


@pytest.mark.parametrize("scenario_id", SCENARIO_IDS)
def test_each_scenario_runs_independently(scenario_id, validators):
    transactions, truth = generate_scenario(scenario_id, **SETTINGS)
    assert (transactions, truth) == generate_scenario(scenario_id, **SETTINGS)
    assert truth["scenario_id"] == scenario_id
    assert len(transactions) == SETTINGS["event_count"]
    transaction_validator, truth_validator = validators
    truth_validator.validate(truth)

    accounts = generate_accounts(
        dataset_id=SETTINGS["dataset_id"],
        seed=SETTINGS["seed"],
        account_count=SETTINGS["account_count"],
    )
    balances = {account.account_id: account.opening_balance_minor for account in accounts}
    total = sum(balances.values())
    ids = set()
    for index, transaction in enumerate(transactions):
        transaction_validator.validate(transaction)
        ids.add(transaction["transaction_id"])
        assert transaction["dataset_id"] == SETTINGS["dataset_id"]
        assert transaction["currency"] == SETTINGS["currency"]
        assert datetime.fromisoformat(transaction["timestamp"]) == (
            SETTINGS["start_time"] + timedelta(minutes=index)
        )
        source = transaction["source_account_id"]
        destination = transaction["destination_account_id"]
        amount = transaction["amount_minor"]
        assert source != destination
        assert 0 < amount <= balances[source]
        balances[source] -= amount
        balances[destination] += amount

    assert len(ids) == len(transactions)
    assert set(truth["transaction_ids"]) <= ids
    assert sum(balances.values()) == total


@pytest.mark.parametrize(
    ("scenario_id", "expected_edges"),
    [
        ("fan-out", [(0, 1), (0, 2), (0, 3)]),
        ("gather-scatter", [(0, 1), (2, 1), (3, 1), (1, 4), (1, 5)]),
        ("scatter-gather", [(0, 1), (0, 2), (0, 3), (1, 4), (2, 4), (3, 4)]),
        ("multi-layer-chain", [(0, 1), (1, 2), (2, 3), (3, 4)]),
        ("circular-network", [(0, 1), (1, 2), (2, 0)]),
        ("connected-networks", [(0, 1), (2, 1), (1, 3), (3, 4), (3, 5)]),
    ],
)
def test_topology_of_planted_transfers(scenario_id, expected_edges):
    transactions, truth = generate_scenario(scenario_id, **SETTINGS)
    planted = set(truth["transaction_ids"])
    roles = {}
    edges = []
    for transaction in transactions:
        if transaction["transaction_id"] in planted:
            source = roles.setdefault(transaction["source_account_id"], len(roles))
            destination = roles.setdefault(transaction["destination_account_id"], len(roles))
            edges.append((source, destination))
    assert edges == expected_edges
    assert len(truth["ring_ids"]) == (2 if scenario_id == "connected-networks" else 1)


def test_merchant_payment_is_present_and_unlabeled():
    settings = SETTINGS | {"event_count": 3}
    (incoming, forwarding, merchant_payment), truth = generate_scenario(
        "merchant-exposure", **settings
    )

    assert incoming["destination_account_id"] == merchant_payment["source_account_id"]
    assert forwarding["source_account_id"] == merchant_payment["source_account_id"]
    assert forwarding["destination_account_id"] != merchant_payment["destination_account_id"]
    assert truth["transaction_ids"] == [
        incoming["transaction_id"],
        forwarding["transaction_id"],
    ]


def test_gradual_emergence_adds_transfers_in_three_windows():
    transactions, truth = generate_scenario("gradual-emergence", **SETTINGS)
    planted = set(truth["transaction_ids"])
    counts = [
        sum(transaction["transaction_id"] in planted for transaction in transactions[i:i + 4])
        for i in (0, 4, 8)
    ]
    assert counts == [1, 2, 3]


def test_normal_has_no_planted_labels_and_fan_in_uses_existing_generator():
    _, truth = generate_scenario("normal", **SETTINGS)
    assert truth["transaction_ids"] == truth["ring_ids"] == []
    assert generate_scenario("fan-in", **SETTINGS) == generate_fan_in(**SETTINGS)


@pytest.mark.parametrize(
    ("scenario_id", "settings", "message"),
    [
        ("unknown", {}, "unknown scenario_id"),
        ("gradual-emergence", {"event_count": 8}, "event_count"),
        ("connected-networks", {"account_count": 5}, "account_count"),
    ],
)
def test_invalid_selections_are_rejected(scenario_id, settings, message):
    with pytest.raises(ValueError, match=message):
        generate_scenario(scenario_id, **(SETTINGS | settings))


def test_export_selects_a_scenario_and_keeps_truth_separate(tmp_path):
    output = tmp_path / "fixture"
    subprocess.run(
        [
            sys.executable, "-B", "-m", "stratum_simulation.export_scenario",
            "circular-network", str(output), "--dataset-id", SETTINGS["dataset_id"],
        ],
        check=True,
    )
    engine = output / "engine"
    assert list(engine.iterdir()) == [engine / "transactions.json"]
    transactions = json.loads((engine / "transactions.json").read_text(encoding="utf-8"))
    truth = json.loads(
        (output / "evaluation/ground-truth.json").read_text(encoding="utf-8")
    )
    assert (transactions, truth) == generate_scenario("circular-network", **SETTINGS)
