"""Export the small Stratum Lab fixture for ingestion tests."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from .accounts import generate_accounts
from .transactions import generate_transactions


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="destination JSON file")
    output = parser.parse_args().output

    accounts = generate_accounts(
        dataset_id="stratum-lab-baseline-v1",
        seed=42,
        account_count=6,
    )
    transactions = generate_transactions(
        accounts,
        seed=42,
        event_count=12,
        start_time=datetime(2026, 1, 1, tzinfo=timezone.utc),
        currency="INR",
    )
    output.write_text(
        json.dumps(transactions, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


if __name__ == "__main__":
    main()
