"""Export a small fan-in fixture to separate ingestion and evaluation files."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from .fan_in import generate_fan_in


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for this fixture")
    output = parser.parse_args().output
    if output.exists():
        parser.error(f"output already exists: {output}")

    transactions, truth = generate_fan_in(
        dataset_id="stratum-lab-fan-in-v1",
        seed=42,
        account_count=6,
        event_count=12,
        start_time=datetime(2026, 1, 1, tzinfo=timezone.utc),
        currency="INR",
    )
    with TemporaryDirectory(dir=output.parent) as temporary:
        staged = Path(temporary) / "fixture"
        (staged / "engine").mkdir(parents=True)
        (staged / "evaluation").mkdir()
        for relative_path, payload in (
            ("engine/transactions.json", transactions),
            ("evaluation/ground-truth.json", truth),
        ):
            (staged / relative_path).write_text(
                json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n"
            )
        staged.rename(output)


if __name__ == "__main__":
    main()
