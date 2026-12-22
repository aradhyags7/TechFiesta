"""Generate fictional account state for the Stratum Lab baseline."""

from dataclasses import dataclass
from random import Random


ACCOUNT_CATEGORIES = (
    "salaried_employee",
    "merchant",
    "business",
    "student",
    "household",
    "freelancer",
)
ACCOUNT_ID_SPACE = range(1 << 48)
MAX_OPENING_BALANCE_MINOR = 1_000_000


@dataclass(frozen=True)
class SyntheticAccount:
    """An account and its initial state inside the simulator."""

    account_id: str
    dataset_id: str
    category: str
    opening_balance_minor: int


def generate_accounts(
    *, dataset_id: str, seed: int, account_count: int
) -> list[SyntheticAccount]:
    """Create a repeatable account set with unique IDs within the generated dataset."""
    if not isinstance(dataset_id, str) or not dataset_id.strip():
        raise ValueError("dataset_id must be a non-blank string")
    if type(seed) is not int or seed < 0:
        raise ValueError("seed must be a non-negative integer")
    if type(account_count) is not int or not 0 <= account_count <= len(ACCOUNT_ID_SPACE):
        raise ValueError("account_count must be an integer between 0 and 2**48")

    random = Random(seed)
    account_numbers = random.sample(ACCOUNT_ID_SPACE, account_count)
    return [
        SyntheticAccount(
            account_id=f"acct-{number:012x}",
            dataset_id=dataset_id,
            category=random.choice(ACCOUNT_CATEGORIES),
            opening_balance_minor=random.randint(0, MAX_OPENING_BALANCE_MINOR),
        )
        for number in account_numbers
    ]
