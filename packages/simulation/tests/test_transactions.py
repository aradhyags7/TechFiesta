from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from stratum_simulation.accounts import SyntheticAccount, generate_accounts
from stratum_simulation.transactions import generate_transactions


@pytest.fixture
def transfer_settings():
    return {
        "seed": 42,
        "event_count": 100,
        "start_time": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "currency": "INR",
    }


@pytest.fixture
def accounts():
    return generate_accounts(dataset_id="synthetic-01", seed=42, account_count=6)


def test_stream_is_reproducible_and_varies_by_seed(accounts, transfer_settings):
    transactions = generate_transactions(accounts, **transfer_settings)
    other_settings = transfer_settings | {"seed": 43}

    assert transactions == generate_transactions(accounts, **transfer_settings)
    assert transactions != generate_transactions(accounts, **other_settings)


def test_stream_preserves_balances_and_orders_transactions(accounts, transfer_settings):
    opening_balances = {
        account.account_id: account.opening_balance_minor for account in accounts
    }
    balances = opening_balances.copy()
    transactions = generate_transactions(accounts, **transfer_settings)

    assert len(transactions) == transfer_settings["event_count"]
    assert len({transaction["transaction_id"] for transaction in transactions}) == len(
        transactions
    )
    for index, transaction in enumerate(transactions):
        sender = transaction["source_account_id"]
        recipient = transaction["destination_account_id"]
        amount = transaction["amount_minor"]
        expected_time = transfer_settings["start_time"] + timedelta(minutes=index)
        assert datetime.fromisoformat(transaction["timestamp"]) == expected_time
        assert transaction["timestamp"].endswith("Z")
        assert transaction["dataset_id"] == "synthetic-01"
        assert transaction["currency"] == "INR"
        assert sender != recipient
        assert type(amount) is int and 0 < amount <= balances[sender]
        balances[sender] -= amount
        balances[recipient] += amount

    assert sum(balances.values()) == sum(opening_balances.values())
    assert [account.opening_balance_minor for account in accounts] == list(
        opening_balances.values()
    )


def test_empty_sender_can_send_after_receiving_funds(transfer_settings):
    accounts = [
        SyntheticAccount("a", "synthetic-01", "merchant", 1),
        SyntheticAccount("b", "synthetic-01", "student", 0),
    ]
    local_timezone = timezone(timedelta(hours=5, minutes=30))
    start_time = datetime(2026, 1, 1, 5, 30, tzinfo=local_timezone)
    settings = transfer_settings | {"event_count": 3, "start_time": start_time}

    first, second, third = generate_transactions(accounts, **settings)

    assert first == {
        "schema_version": "1.0.0",
        "transaction_id": "tx-00000001",
        "dataset_id": "synthetic-01",
        "source_account_id": "a",
        "destination_account_id": "b",
        "amount_minor": 1,
        "currency": "INR",
        "timestamp": "2026-01-01T00:00:00Z",
    }
    assert second["source_account_id"] == "b"
    assert third["source_account_id"] == "a"


def test_zero_events_returns_empty_stream(transfer_settings):
    assert generate_transactions([], **(transfer_settings | {"event_count": 0})) == []


@pytest.mark.parametrize(
    ("field", "invalid_value"),
    [
        ("seed", -1),
        ("event_count", True),
        ("start_time", datetime(2026, 1, 1)),
        ("currency", "inr"),
    ],
)
def test_rejects_invalid_transfer_settings(
    accounts, transfer_settings, field, invalid_value
):
    with pytest.raises(ValueError, match=field):
        generate_transactions(accounts, **(transfer_settings | {field: invalid_value}))


def test_rejects_invalid_account_sets(accounts, transfer_settings):
    with pytest.raises(ValueError, match="at least two accounts"):
        generate_transactions(accounts[:1], **transfer_settings)
    with pytest.raises(ValueError, match="unique"):
        generate_transactions([accounts[0], accounts[0]], **transfer_settings)
    with pytest.raises(ValueError, match="dataset_id"):
        other = replace(accounts[1], dataset_id="synthetic-02")
        generate_transactions([accounts[0], other], **transfer_settings)
    with pytest.raises(ValueError, match="positive opening balance"):
        empty_accounts = [replace(account, opening_balance_minor=0) for account in accounts]
        generate_transactions(empty_accounts, **transfer_settings)
