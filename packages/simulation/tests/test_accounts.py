import pytest

from stratum_simulation.accounts import ACCOUNT_CATEGORIES, generate_accounts


def test_accounts_are_reproducible_and_vary_by_seed():
    accounts = generate_accounts(dataset_id="synthetic-01", seed=42, account_count=6)

    assert accounts == generate_accounts(
        dataset_id="synthetic-01", seed=42, account_count=6
    )
    assert accounts != generate_accounts(
        dataset_id="synthetic-01", seed=43, account_count=6
    )


def test_accounts_have_unique_ids_and_valid_initial_state():
    accounts = generate_accounts(dataset_id="synthetic-01", seed=42, account_count=100)

    assert len(accounts) == 100
    assert len({account.account_id for account in accounts}) == len(accounts)
    for account in accounts:
        assert account.account_id.startswith("acct-")
        assert account.dataset_id == "synthetic-01"
        assert account.category in ACCOUNT_CATEGORIES
        assert type(account.opening_balance_minor) is int
        assert 0 <= account.opening_balance_minor <= 1_000_000


def test_zero_accounts_returns_empty_list():
    assert generate_accounts(dataset_id="synthetic-01", seed=0, account_count=0) == []


@pytest.mark.parametrize(
    ("field", "invalid_value"),
    [
        ("dataset_id", ""),
        ("dataset_id", " "),
        ("seed", -1),
        ("seed", True),
        ("account_count", -1),
        ("account_count", 1.5),
        ("account_count", 2**48 + 1),
    ],
)
def test_rejects_invalid_account_settings(field, invalid_value):
    settings = {"dataset_id": "synthetic-01", "seed": 42, "account_count": 6}
    settings[field] = invalid_value

    with pytest.raises(ValueError, match=field):
        generate_accounts(**settings)
