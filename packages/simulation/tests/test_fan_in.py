import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from stratum_simulation.accounts import generate_accounts
from stratum_simulation.fan_in import generate_fan_in


SETTINGS = {
    "dataset_id": "stratum-lab-fan-in-v1",
    "seed": 42,
    "account_count": 6,
    "event_count": 12,
    "start_time": datetime(2026, 1, 1, tzinfo=timezone.utc),
    "currency": "INR",
}
SCHEMAS = Path(__file__).resolve().parents[3] / "contracts/schemas/v1"


@pytest.mark.parametrize("seed", [0, 17, 42])
def test_fan_in_is_reproducible_and_preserves_balances(seed):
    settings = SETTINGS | {"seed": seed}
    transactions, truth = generate_fan_in(**settings)

    assert (transactions, truth) == generate_fan_in(**settings)
    assert (transactions, truth) != generate_fan_in(**(settings | {"seed": seed + 1}))
    assert len(transactions) == settings["event_count"]
    by_id = {transaction["transaction_id"]: transaction for transaction in transactions}
    assert len(by_id) == len(transactions)
    planted = [by_id[transaction_id] for transaction_id in truth["transaction_ids"]]
    assert len(planted) == 3
    assert len({transaction["source_account_id"] for transaction in planted}) == 3
    assert len({transaction["destination_account_id"] for transaction in planted}) == 1

    accounts = generate_accounts(
        dataset_id=settings["dataset_id"], seed=seed, account_count=settings["account_count"]
    )
    balances = {account.account_id: account.opening_balance_minor for account in accounts}
    opening_total = sum(balances.values())
    for index, transaction in enumerate(transactions):
        source = transaction["source_account_id"]
        destination = transaction["destination_account_id"]
        amount = transaction["amount_minor"]
        assert source != destination
        assert 0 < amount <= balances[source]
        balances[source] -= amount
        balances[destination] += amount
        assert datetime.fromisoformat(transaction["timestamp"]) == (
            settings["start_time"] + timedelta(minutes=index)
        )
    assert sum(balances.values()) == opening_total


def test_fan_in_can_run_with_only_the_planted_transfers():
    transactions, truth = generate_fan_in(
        **(SETTINGS | {"account_count": 4, "event_count": 3})
    )

    assert truth["transaction_ids"] == [
        transaction["transaction_id"] for transaction in transactions
    ]


@pytest.mark.parametrize(("field", "value"), [("account_count", 3), ("event_count", 2)])
def test_fan_in_rejects_counts_below_scenario_minimum(field, value):
    with pytest.raises(ValueError, match=field):
        generate_fan_in(**(SETTINGS | {field: value}))


def test_export_separates_truth_and_validates_both_files(tmp_path):
    output = tmp_path / "fan-in"
    command = [sys.executable, "-B", "-m", "stratum_simulation.export_fan_in", str(output)]
    subprocess.run(command, check=True)

    engine_dir = output / "engine"
    assert list(engine_dir.iterdir()) == [engine_dir / "transactions.json"]
    transactions = json.loads((engine_dir / "transactions.json").read_text("utf-8"))
    truth = json.loads((output / "evaluation/ground-truth.json").read_text("utf-8"))
    assert (transactions, truth) == generate_fan_in(**SETTINGS)

    for schema_path, records in (
        ("domain/transaction.schema.json", transactions),
        ("simulation/ground-truth.schema.json", [truth]),
    ):
        schema = json.loads((SCHEMAS / schema_path).read_text("utf-8"))
        validator = Draft202012Validator(
            schema, format_checker=Draft202012Validator.FORMAT_CHECKER
        )
        for record in records:
            validator.validate(record)

    # A repeated export must preserve the existing fixture.
    repeat = subprocess.run(command, capture_output=True, text=True)
    assert repeat.returncode != 0
    assert "output already exists" in repeat.stderr
    assert json.loads((engine_dir / "transactions.json").read_text("utf-8")) == transactions
