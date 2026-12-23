import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from stratum_simulation import combined
from stratum_simulation.scenarios import SCENARIO_IDS


SETTINGS = {
    "dataset_id": "synthetic-03",
    "seed": 42,
    "account_count": 6,
    "event_count": 12,
    "start_time": datetime(2026, 1, 1, tzinfo=timezone.utc),
    "currency": "INR",
}
SCHEMAS = Path(__file__).resolve().parents[3] / "contracts/schemas/v1"


def test_combined_export_is_reproducible_and_v1_valid(tmp_path):
    for folder in ("first", "second"):
        subprocess.run(
            [
                sys.executable, "-B", "-m", "stratum_simulation.export_scenario",
                "all", str(tmp_path / folder), "--dataset-id", SETTINGS["dataset_id"],
            ],
            check=True,
        )

    first = tmp_path / "first"
    second = tmp_path / "second"
    paths = {"engine/transactions.json", "evaluation/ground-truth.json"}
    assert {path.relative_to(first).as_posix() for path in first.rglob("*.json")} == paths
    for path in paths:
        assert (first / path).read_bytes() == (second / path).read_bytes()
    transactions = json.loads((first / "engine/transactions.json").read_bytes())
    truths = json.loads((first / "evaluation/ground-truth.json").read_bytes())

    for schema_path, records in (
        ("domain/transaction.schema.json", transactions),
        ("simulation/ground-truth.schema.json", truths),
    ):
        schema = json.loads((SCHEMAS / schema_path).read_bytes())
        validator = Draft202012Validator(
            schema, format_checker=Draft202012Validator.FORMAT_CHECKER
        )
        for record in records:
            validator.validate(record)

    assert len(transactions) == len(SCENARIO_IDS) * SETTINGS["event_count"]
    timestamps = [datetime.fromisoformat(transaction["timestamp"]) for transaction in transactions]
    assert timestamps == sorted(timestamps)
    assert {transaction["dataset_id"] for transaction in transactions} == {
        SETTINGS["dataset_id"]
    }
    ids = {transaction["transaction_id"] for transaction in transactions}
    assert len(ids) == len(transactions)
    assert [truth["scenario_id"] for truth in truths] == list(SCENARIO_IDS)
    assert truths[0]["transaction_ids"] == truths[0]["ring_ids"] == []
    labeled = [transaction_id for truth in truths for transaction_id in truth["transaction_ids"]]
    rings = [ring for truth in truths for ring in truth["ring_ids"]]
    assert len(set(labeled)) == len(labeled)
    assert set(labeled) <= ids
    assert len(set(rings)) == len(rings)


def test_combined_remaps_overlapping_source_ids_and_preserves_exact_labels(monkeypatch):
    def generate_stub(scenario_id, **settings):
        amounts = [11, 12] if scenario_id == "fan-in" else [21, 22]
        records = [
            {
                "schema_version": "1.0.0",
                "transaction_id": f"tx-{index}",
                "dataset_id": settings["dataset_id"],
                "source_account_id": "a",
                "destination_account_id": "b",
                "amount_minor": amount,
                "currency": settings["currency"],
                "timestamp": (
                    settings["start_time"] + timedelta(minutes=index)
                ).isoformat().replace("+00:00", "Z"),
            }
            for index, amount in enumerate(amounts)
        ]
        return records, {
            "schema_version": "1.0.0",
            "scenario_id": scenario_id,
            "ring_ids": ["ring-01"],
            "transaction_ids": ["tx-1"] if scenario_id == "fan-in" else ["tx-0"],
        }

    monkeypatch.setattr(combined, "generate_scenario", generate_stub)
    transactions, truths = combined.generate_combined(["fan-in", "fan-out"], **SETTINGS)
    by_amount = {record["amount_minor"]: record for record in transactions}

    assert truths[0]["transaction_ids"] == [by_amount[12]["transaction_id"]]
    assert truths[1]["transaction_ids"] == [by_amount[21]["transaction_id"]]
    for field in ("source_account_id", "destination_account_id"):
        assert by_amount[11][field] == by_amount[12][field]
        assert by_amount[21][field] == by_amount[22][field]
        assert by_amount[11][field] != by_amount[21][field]
    assert len({
        record[field]
        for record in transactions
        for field in ("source_account_id", "destination_account_id")
    }) == 4


def test_combined_selection_order_is_stable_and_seed_changes_output():
    scenarios = ["merchant-exposure", "normal", "fan-in"]
    result = combined.generate_combined(scenarios, **SETTINGS)
    assert result == combined.generate_combined(scenarios[::-1], **SETTINGS)
    assert result != combined.generate_combined(scenarios, **(SETTINGS | {"seed": 43}))
    assert {truth["scenario_id"] for truth in result[1]} == set(scenarios)


@pytest.mark.parametrize("scenarios", [[], ["normal", "normal"], ["unknown"]])
def test_rejects_invalid_combined_selections(scenarios):
    with pytest.raises(ValueError):
        combined.generate_combined(scenarios, **SETTINGS)
