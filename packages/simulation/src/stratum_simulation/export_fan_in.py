"""Export a small fan-in fixture to separate ingestion and evaluation files."""

import argparse
from datetime import datetime, timezone
from pathlib import Path

from .export_scenario import write_fixture
from .fan_in import generate_fan_in


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for this fixture")
    output = parser.parse_args().output
    transactions, truth = generate_fan_in(
        dataset_id="stratum-lab-fan-in-v1",
        seed=42,
        account_count=6,
        event_count=12,
        start_time=datetime(2026, 1, 1, tzinfo=timezone.utc),
        currency="INR",
    )
    try:
        write_fixture(output, transactions, truth)
    except OSError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
